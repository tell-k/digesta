#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6", "playwright>=1.48", "pillow>=10", "numpy>=1.26", "fonttools>=4.47"]
# ///
"""会議の録画と文字起こしから、議事録・グラレコ画像・ダイジェスト動画を作るビルドツール。

usage: uv run digest.py <command> <会議のディレクトリ> [options]

  init       digest/ のひな形を作り、音声抽出と文字起こしの取り込みをする
  minutes    digest/minutes.md を output/ に出す                     [--format md|docx|both]
  sheet      元動画のコンタクトシート(全体像の把握用)を作る          [--step 秒]
  grid       指定秒のフレームにグリッドを重ねて出す(クロップ座標の特定用)  秒 ...
  crop       指定秒のフレームから画面共有の領域を自動で検出し、crop の値を出す    秒 ...
  frames     完成動画の確認用に、区切りごとのフレームを 1 枚の一覧にする         [--all]
  plan       episode.yaml / cuts.yaml / narration.md を検査し、ビルド前に尺の見積もりを出す
  image      digest/grareco.html を描画して output/ に PNG を出す           [--split]
             --split で、章ごとのパネル(.panel / .col)も 16:9 の画像(<名前>_graphic_chN.png。file_names: ja なら _グラレコ_章N.png)に切り出す(Slack にスレッドで貼る用)
  narration  digest/narration.md から音声を合成する                  [--only 名前,名前] [--force]
  bgm        BGM を生成する                                          [--force]
  video      動画を作る(変わった部分だけ作り直す)                      [--force] [--no-bgm]
  voices     声のサンプルを作る                                      声の名前 ...
  chars      digest/chars.yaml のキャラクター画像を Gemini で生成する     [--only 名前,名前] [--force]
  wipe       設定 wipe のキャラクター(右下のワイプでナレーションを喋る)の画像を Gemini で作り、口と目の差分を組み立てる  [--force]
  status     設定と、各成果物が最新かどうかを表示する
  shot       記事のページの最初の画面を digest/media/<名前>.png に撮る(スライドの kind: shot 用)    名前 URL
  figures    記事の本文の画像と og:image を digest/media/<名前>_NN.* に取り出し、一覧 <名前>_sheet.jpg を作る    名前 URL

人が編集するのは digest/ 直下のテキスト(minutes.md / narration.md / cuts.yaml / episode.yaml / grareco.html / icons.js)と、
設定・ルール・人名と用語の用語集を書く digesta.md(プロジェクト直下と会議フォルダ。会議のほうが優先)。
digest/lib と digest/work は自動生成なので編集しない。
"""
import argparse, base64, hashlib, ipaddress, json, math, os, re, shutil, socket, subprocess, sys, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from functools import cache

import yaml

SKILL = Path(__file__).resolve().parent.parent
FONT_CACHE = Path.home() / ".cache/digesta/fonts"
VIDEO_EXT, AUDIO_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".webm"), (".m4a", ".mp3", ".wav", ".aac")
STYLES = SKILL / "assets/styles"
GENRES = {
    "meeting": {},
    "ceremony": {"style": "business"},
    "conference": {"style": "breeze", "bgm_prompt": "Light modern instrumental with a steady pulse, unobtrusive under conference talks."},
    "council": {"style": "business", "bgm_prompt": "Minimal quiet neutral instrumental, no dramatic changes or vocals.",
                "voice_style": "Read the proceedings in Japanese in a calm, neutral, factual tone."},
    "wedding": {"bgm_prompt": "Bright celebratory acoustic instrumental, warm piano and gentle strings, no vocals.",
                "voice_style": "Warm and sincere Japanese narration, gentle pace with natural pauses."},
    "event": {"bgm_prompt": "Energetic instrumental groove, crisp drums and bright hooks, no vocals."},
}

# layout: wide の話題名を置く位置(ASS の配置と座標)。none は出さない
TOPIC_TITLE_POS = {"top-left": "\\an7\\pos(60,48)", "top-right": "\\an9\\pos(1860,48)", "none": ""}

DEFAULTS = {
    "genre": "meeting",
    "style": "doodle",  # 見た目のスタイル。styles_path の各フォルダか assets/styles/ にあるフォルダ名(doodle / business / …)
    # 追加のスタイルを探すフォルダ。os.pathsep(":")区切りの文字列か YAML のリスト。相対パスはプロジェクトのフォルダ(会議の親)から。
    # 環境変数 DIGESTA_STYLES_PATH も同じ形式で足せる。同じ名前のスタイルは、設定 > 環境変数 > 同梱 の順に先に見つかったものを使う
    "styles_path": "",
    # 外部 API(Gemini TTS / Lyria)に原稿を送ってよいか。ask=未確認(使おうとすると止まる)、allow=送ってよい、deny=送らない(say と BGM なしに切り替える)
    "external_api": "ask",
    "minutes_format": "md",  # 議事録の出力形式: md / docx / both
    "narration": "gemini",  # gemini / voicevox / say / none
    "voice": "Leda",  # gemini の声
    "voice_style": "a young woman in her early twenties narrating a friendly internal recap video in Japanese; bright, cheerful and natural, clear articulation, slightly brisk pace",
    "gemini_tts_model": "gemini-3.8-flash-tts",
    "gemini_asr_model": "gemini-3.8-flash",  # asr.py check-narration の聞き取りに使うモデル
    "image_model": "gemini-3.1-flash-image",  # キャラクター画像の生成に使うモデル
    "voicevox_speaker": 2,  # 四国めたん(ノーマル)
    "say_voice": "Kyoko",
    "bgm": "lyria",  # lyria / none / 音声ファイルのパス(会議のディレクトリからの相対)
    "bgm_model": "lyria-3.5",
    "bgm_gain": 0.166,  # BGM の基準音量(声がないときの音量)。-12 LUFS 前後の曲を約 -28 LUFS に下げる値。帯域を削るぶん、実際はもう少し小さい
    "bgm_prompt": "",  # 空ならスタイルの既定(style.yaml)を使う
    "clean_audio": True,  # 元音声の整音(低域カット・軽いノイズ除去・軽いコンプレッサー)
    "credit": "",  # 締めカードの最下部に出す表記。voicevox を使うなら必須(例: ナレーション VOICEVOX:四国めたん)
    "fps": 24,
    "asr_prompt": "",  # 文字起こしに渡す固有名詞のヒント(asr.py が使う)
    "output_dir": "output",
    "file_names": "en",  # 成果物のファイル名: en(_digest.mp4 など)/ ja(_ダイジェスト.mp4 など)
    # ワイプ: 画面の右下に丸い窓を出し、キャラクターがナレーションに合わせて口を動かす(切り抜きの間は聞き役でうなずく)。
    # 値はキャラクターのフォルダ(プロジェクトのフォルダからの相対)。中に wipe.yaml(prompt: 見た目の英文)を置き、digest.py wipe で画像を作る。空ならワイプなし
    "wipe": "",
    "wipe_size": 250,  # ワイプの直径(px、1920x1080 の画面で)
    "wipe_pos": "1780,945",  # 本編(切り抜き・スライド)でのワイプの中心。既定は字幕の枠の右端
    # カード(オープニング・章・まとめ・締め)でのワイプの中心。"x,y" か、カード名ごとの辞書({default: "x,y", opening: "x,y"})
    "wipe_pos_card": "1780,945",
    "wipe_sub_x": 850,  # ワイプがあるときの、録画がない話題(スライド)の字幕の中心の x(ワイプなしなら 960)
    "wipe_name": "",  # ワイプのキャラクターの名前。narration.md に ## intro(自己紹介)があるとき、オープニングの間だけ名札に出す
    "card_subs": True,  # カード(オープニング・章・まとめ・締め)のナレーションを字幕にする
    "card_subs_overlay": True,  # カードを縮めず、白い縁取りの字幕をカードの下の方に重ねる(layout: full と同じ出し方)。false ならカードを少し縮めて下に字幕の帯を作る(左右と下に余白が出る)
    "wipe_bg": "#dcebf7",  # ワイプの窓の背景色
    "wipe_ring": "#ffffff",  # ワイプの縁の色
    # 画面の型。frame = 会議ダイジェストの型(枠・章の一覧・字幕の帯に 1344x756 のスライド、章カード・まとめカード)。
    # full = 枠なしの全画面(Web サービスの紹介動画など)。スライドは 1920x1080 で描き、カードは full_cards に挙げたものだけ出す。録画の切り抜き(clips)は使えない
    "layout": "wide",  # 録画は全幅、スライドは従来の枠付き
    "topic_title": "top-left",  # layout: wide で冒頭 3 秒だけ出す話題名の位置: top-left / top-right / none。録画の左上にロゴがあるなら top-right
    "size": "1920x1080",  # layout: full のみ 1080x1920 も選べる
    "full_cards": "opening,outro",  # layout: full で出すカード。opening / chapter / recap / ending / outro をカンマ区切りか YAML のリストで
    "full_subs": True,  # layout: full で、スライドのナレーションを画面の下に字幕で出す(白い文字に黒い縁)
}
# 合成は RGB で行い、最後に一度だけ bt709 リミテッドレンジへ変換する(カードと本編で色を揃えるため)
RGB_IN = "in_color_matrix=bt709:in_range=tv:out_range=pc,format=gbrp"
TOYUV = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
TAG = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
BGM_EQ = "highpass=f=120,lowpass=f=4500,equalizer=f=2500:t=q:w=1.2:g=-6"  # BGM から声の帯域と高域を引く
CLEAN = "highpass=f=70,afftdn=nr=10:nf=-45:tn=1,acompressor=threshold=-21dB:ratio=2.5:attack=8:release=180:makeup=1.5"
ASS_HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{font},56,&H0022262B,&H0022262B,&H00FFFFFF,&H00000000,0,0,0,0,100,100,1,0,1,0,0,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


# ---------- 共通 ----------
def die(msg):
    sys.exit("エラー: " + msg)


def run(cmd, cwd=None):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    if r.returncode:
        die("コマンド失敗: " + " ".join(str(c) for c in cmd[:6]) + " …\n" + r.stderr[-3000:])
    return r


def dur_of(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]))


def ts(t):
    return f"{int(t // 60)}:{t % 60:05.2f}"


def ass_ts(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def ass_sec(s):
    h, m, sec = s.split(":")
    return int(h) * 3600 + int(m) * 60 + float(sec)


def caption_cues(ass, offset):
    """区切りの字幕(.ass)を、完成動画の時刻にずらして (開始, 終了, 文) で返す。字幕のない区切りは空"""
    cues = []
    if not ass.exists():
        return cues
    for line in ass.read_text(encoding="utf-8").splitlines():
        if not line.startswith("Dialogue:"):
            continue
        f = line.split(",", 9)
        if f[4] == "Topic":
            continue
        text = re.sub(r"\{[^}]*\}", "", f[9]).replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ").strip()
        if text:
            cues.append((offset + ass_sec(f[1]), offset + ass_sec(f[2]), text))
    return cues


def write_captions(movie, cues):
    """YouTube などに字幕として上げる SRT / VTT を、動画と同じ名前で隣に書く"""
    def stamp(t, sep):
        ms = round(t * 1000)
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02}:{m:02}:{s:02}{sep}{ms:03}"
    srt = "".join(f"{i}\n{stamp(s, ',')} --> {stamp(e, ',')}\n{t}\n\n" for i, (s, e, t) in enumerate(cues, 1))
    vtt = "WEBVTT\n\n" + "".join(f"{stamp(s, '.')} --> {stamp(e, '.')}\n{t}\n\n" for s, e, t in cues)
    movie.with_suffix(".srt").write_text(srt, encoding="utf-8")
    movie.with_suffix(".vtt").write_text(vtt, encoding="utf-8")


def sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else json.dumps(p, ensure_ascii=False, sort_keys=True, default=str).encode())
        h.update(b"\0")
    return h.hexdigest()[:20]


def fresh(path, key):
    """path が key と同じ入力から作られていれば True(作り直し不要)"""
    k = Path(str(path) + ".key")
    return Path(path).exists() and k.exists() and k.read_text(encoding="utf-8") == key


def mark(path, key):
    Path(str(path) + ".key").write_text(key, encoding="utf-8")


def style_dirs(setting, base):
    """スタイルを探すフォルダの一覧。設定 styles_path、環境変数 DIGESTA_STYLES_PATH、同梱の assets/styles の順"""
    items = setting if isinstance(setting, list) else str(setting or "").split(os.pathsep)
    items += os.environ.get("DIGESTA_STYLES_PATH", "").split(os.pathsep)
    dirs = [(base / Path(i).expanduser()).resolve() for i in map(str.strip, map(str, items)) if i]
    return list(dict.fromkeys(dirs + [STYLES]))


def frontmatter(path):
    """Markdown 冒頭の --- で挟んだ YAML を dict で返す"""
    if not path.exists():
        return {}
    s = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", s, re.S)
    return (yaml.safe_load(m.group(1)) or {}) if m else {}


def glossary_terms(ep):
    """プロジェクトと会議フォルダの用語集を合わせて {表記: 語} で返す。同じ語は会議フォルダのものが丸ごと勝つ
    (読みを書かずに語だけ書けば、その会議ではプロジェクトの読み替えを止められる)"""
    return {**{r["表記"]: r for r in glossary(ep.digesta)}, **{r["表記"]: r for r in glossary(ep.digesta_local)}}


def glossary(path):
    """digesta.md の「## 用語集」節を [{表記, 読み, 聞き違い, メモ}] で返す。
    行頭の「- 」が語。その子の箇条の「読み:」「聞き違い:」が値、それ以外の子の箇条がメモ"""
    if not path.exists():
        return []
    rows, on = [], False
    for line in re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.S).splitlines():
        if re.match(r"^##\s", line):
            on = line[2:].strip().startswith("用語集")
            continue
        if not on:
            continue
        m = re.match(r"^- +(.+?)\s*$", line)
        if m:
            rows.append({"表記": m.group(1), "読み": "", "聞き違い": "", "メモ": ""})
            continue
        m = re.match(r"^\s+[-*] +(.+?)\s*$", line)
        if m and rows:
            k = re.match(r"^(読み|聞き違い)\s*[:：]\s*(.*)$", m.group(1))
            if k:
                rows[-1][k.group(1)] = k.group(2)
            else:
                rows[-1]["メモ"] = (rows[-1]["メモ"] + " " + m.group(1)).strip()
    return rows


class Ep:
    """会議1回分のディレクトリ"""

    def __init__(self, d):
        self.root = Path(d).resolve()
        if not self.root.is_dir():
            die(f"ディレクトリがない: {d}")
        self.name = self.root.name
        self.digest = self.root / "digest"
        self.lib = self.digest / "lib"
        self.work = self.digest / "work"
        # 設定・ルール・用語集のファイル: プロジェクト共通(../digesta.md)と、会議ごと(digesta.md)
        self.digesta = self.root.parent / "digesta.md"
        self.digesta_local = self.root / "digesta.md"
        # 設定: 既定 < ジャンル < プロジェクト共通(../digesta.md) < 会議(digesta.md)
        # ../digest-rules.md と digest/rules.md は以前の置き場所。あればそれぞれの層の下に読む
        settings = {**frontmatter(self.root.parent / "digest-rules.md"), **frontmatter(self.digesta),
                    **frontmatter(self.digest / "rules.md"), **frontmatter(self.digesta_local)}
        genre = settings.get("genre", DEFAULTS["genre"])
        if not isinstance(genre, str) or genre not in GENRES:
            die(f"genre は {' / '.join(GENRES)} のどれか(いまは {genre!r})")
        self.cfg = {**DEFAULTS, **GENRES[genre], **settings}
        unknown = set(self.cfg) - set(DEFAULTS) - {"video"}
        if unknown:
            print("注意: 知らない設定キー(無視する):", ", ".join(sorted(unknown)))
        if self.cfg["external_api"] == "deny":  # 外部送信しない設定なら、ローカルで済む方法に切り替える
            if self.cfg["narration"] == "gemini":
                self.cfg["narration"] = "say"
            if self.cfg["bgm"] == "lyria":
                self.cfg["bgm"] = "none"
        self.out = self.root / self.cfg["output_dir"]
        if self.cfg["file_names"] not in self.FILE_NAMES:
            die(f"file_names は {' / '.join(self.FILE_NAMES)} のどれか(いまは {self.cfg['file_names']!r})")
        self.fps = int(self.cfg["fps"])
        self.style_dirs = style_dirs(self.cfg["styles_path"], self.root.parent)
        self.style_dir = next((d / str(self.cfg["style"]) for d in self.style_dirs if (d / str(self.cfg["style"]) / "style.yaml").exists()), None)
        if not self.style_dir:
            names = sorted({p.name for d in self.style_dirs if d.is_dir() for p in d.iterdir() if (p / "style.yaml").exists()})
            die(f"スタイル '{self.cfg['style']}' がない。使えるのは: " + ", ".join(names) + "\n探したフォルダ: " + ", ".join(map(str, self.style_dirs)))
        self.style = yaml.safe_load((self.style_dir / "style.yaml").read_text(encoding="utf-8")) or {}
        self.fonts = {k: tuple(v) for k, v in (self.style.get("fonts") or {}).items()}
        # 引用符なしの 0xf0f0f0 は YAML が整数(15790320)として読む。そのまま文字列にして ffmpeg に渡すと
        # 先頭6桁「157903」の濃い緑になり、カードの出入りが緑を経由していた。16進に戻して渡す
        paper = self.style.get("paper", "0xffffff")
        self.paper = f"0x{paper:06x}" if isinstance(paper, int) else str(paper)
        if not self.cfg["bgm_prompt"]:
            self.cfg["bgm_prompt"] = GENRES[genre].get("bgm_prompt") or self.style.get("bgm_prompt", "")
        self.ass_head = ASS_HEAD.format(font=self.style.get("subtitle_font", "sans-serif"))
        # 録画がない話題(スライド)の字幕の中心の x。ワイプはナレーションの間だけ出て字幕の枠の右端に重なるので、左へ寄せる(2 行・28 字でも届かない位置)。
        # 発表者の切り抜きの間はワイプを出さないので、切り抜きの字幕は中央のまま
        self.sub_x = int(self.cfg["wipe_sub_x"]) if self.cfg["wipe"] else 960
        # カードのナレーションの字幕(下の帯に出す)
        self.card_ass_head = self.ass_head.replace("\n\n[Events]", "\nStyle: Narr,{font},46,&H0022262B,&H0022262B,&H00FFFFFF,&H00000000,0,0,0,0,100,100,1,0,1,0,0,5,60,60,0,1\n\n[Events]".replace("{font}", self.style.get("subtitle_font", "sans-serif")))
        self.has_intro = False
        if self.cfg["layout"] not in ("wide", "frame", "full"):
            die(f"設定 layout は wide / frame / full(いまは {self.cfg['layout']!r})")
        self.full = self.cfg["layout"] == "full"
        if self.cfg["size"] not in ("1920x1080", "1080x1920"):
            die("size は 1920x1080 / 1080x1920")
        self.portrait = self.cfg["size"] == "1080x1920"
        if self.portrait and (not self.full or self.cfg["wipe"]):
            die("縦型は layout: full、ワイプなしで指定する")
        self.size = (1080, 1920) if self.portrait else (1920, 1080)
        self.slide_size = self.size if self.portrait else (1344, 756)
        self.full_pos = "500,1440" if self.portrait else "960,1000"
        self.line_width = 16 if self.portrait else 28
        self.wide = self.cfg["layout"] == "wide"
        if self.cfg["topic_title"] not in TOPIC_TITLE_POS:
            die(f"設定 topic_title は {' / '.join(TOPIC_TITLE_POS)}(いまは {self.cfg['topic_title']!r})")
        self.clip_size = (1920, 1080) if self.wide else (1344, 756)
        # カードの字幕を、カードを縮めずに重ねるか(全画面では常に重ねる)
        self.card_overlay = self.full or bool(self.cfg["card_subs_overlay"])
        fc = self.cfg["full_cards"]
        self.full_cards = {x.strip() for x in (fc if isinstance(fc, list) else str(fc).split(",")) if x.strip()}
        # 全画面の字幕: 白い文字に黒い縁と薄い影(背景の色を選ばない)
        self.full_ass_head = self.ass_head.replace("\n\n[Events]", "\nStyle: Full,{font},54,&H00FFFFFF,&H00FFFFFF,&H00141414,&H64000000,0,0,0,0,100,100,1,0,1,4,2,5,60,60,0,1\n\n[Events]".replace("{font}", self.style.get("subtitle_font", "sans-serif")))

        if self.portrait:
            self.full_ass_head = self.full_ass_head.replace("PlayResX: 1920", "PlayResX: 1080").replace("PlayResY: 1080", "PlayResY: 1920")

    def card_on(self, kind):
        """そのカード(opening / chapter / recap / ending / outro)を出すか。layout: frame ならすべて出す"""
        return not self.full or kind in self.full_cards

    def need_digest(self):
        if not self.digest.is_dir():
            die(f"{self.digest} がない。先に init を実行する")
        self.work.mkdir(exist_ok=True)

    def need_external(self, what):
        """外部 API を使う前に、送ってよいと確認済みかを見る"""
        if self.cfg["external_api"] != "allow":
            die(f"{what} は外部 API に内容を送る。このプロジェクトではまだ確認が取れていない(external_api: {self.cfg['external_api']})。\n"
                f"ユーザーに「ナレーション原稿と音楽の指示を Google(Gemini)に送ってよいか」を確認し、答えを {self.digesta} の冒頭の設定に\n"
                "external_api: allow(送ってよい)か external_api: deny(送らない。macOS の音声・BGM なしになる)として書いてから、もう一度実行する")

    def media(self, kinds=VIDEO_EXT, required=True):
        """録画(または音声)のファイル。required=False なら、ないときは None を返す"""
        if self.cfg.get("video"):
            return self.root / self.cfg["video"]
        vs = sorted(p for p in self.root.iterdir() if p.suffix.lower() in kinds)
        if not vs and not required:
            return None
        if len(vs) != 1:
            die(f"録画ファイルが {len(vs)} 個ある({'/'.join(kinds)})。会議の digesta.md の設定に video: ファイル名 を書いて指定する")
        return vs[0]

    @property
    def video(self):
        return self.media(VIDEO_EXT)

    # 成果物のファイル名。設定の file_names で切り替える(例: 2026-10-02_digest.mp4 / 2026-10-02_ダイジェスト.mp4)
    FILE_NAMES = {
        "en": {"minutes": "summary", "image": "graphic", "movie": "digest", "thumb": "thumbnail", "chapter": "ch"},
        "ja": {"minutes": "要約", "image": "グラレコ", "movie": "ダイジェスト", "thumb": "サムネイル", "chapter": "章"},
    }

    @property
    def NAMES(self):
        return self.FILE_NAMES[self.cfg["file_names"]]

    def doc(self, kind, ext):
        return self.out / f"{self.name}_{self.NAMES.get(kind, kind)}.{ext}"

    def image(self, size):
        return self.out / f"{self.name}_{self.NAMES['image']}_{size}.png"

    @property
    def grareco_src(self):
        """グラレコの HTML。スタイルごとに grareco.<style>.html があればそれを、なければ grareco.html"""
        styled = self.digest / f"grareco.{self.cfg['style']}.html"
        return styled if styled.exists() else self.digest / "grareco.html"

    @property
    def movie(self):
        return self.out / f"{self.name}_{self.NAMES['movie']}.mp4"

    @property
    def thumb(self):
        return self.out / f"{self.name}_{self.NAMES['thumb']}.png"

    def episode(self):
        """episode.yaml に cuts.yaml の話題(題名・アイコン)を合わせたもの。カードと枠が読む"""
        f = self.digest / "episode.yaml"
        if not f.exists():
            die("digest/episode.yaml がない")
        ep = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        cuts = self.cuts(required=False)
        for i, ch in enumerate(ep.get("chapters", [])):
            ch["n"] = i + 1
            ch.setdefault("who", ""); ch.setdefault("face", [])
            if ch.get("color") not in ("coral", "magenta", "orange", "teal", "blue", "purple", "green"):
                die(f"episode.yaml: {i + 1}章の color は coral/magenta/orange/teal/blue/purple/green のどれか")
            ch["topics"] = [{"title": t["title"], "icons": t.get("icons", []), **({"slide": t["slide"]} if t.get("slide") else {}),
                             **({"slides": t["slides"]} if t.get("slides") else {})} for t in cuts.get(i + 1, [])]
        ep.setdefault("label", self.name); ep.setdefault("number", ""); ep.setdefault("badge", "ダイジェスト")
        ep.setdefault("series", ""); ep.setdefault("date", "")
        ep["credit"] = self.cfg["credit"]
        if self.portrait:
            ep["accent"] = self.style.get("accent", "#215496")
        # 録画がない話題のスライド(lib/slide.html)が使う、スタイルの字幕フォントと背景色
        ep["slide_font"] = re.sub(r"\s+(Thin|Light|Regular|Medium|SemiBold|Bold|ExtraBold|Black)$", "", str(self.style.get("subtitle_font", "sans-serif")))
        ep["slide_paper"] = "#" + self.paper[2:] if self.paper.startswith("0x") else self.paper
        return ep

    def cuts(self, required=True):
        """cuts.yaml → {章番号: [話題, ...]}"""
        f = self.digest / "cuts.yaml"
        if not f.exists():
            if required:
                die("digest/cuts.yaml がない")
            return {}
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or []
        return {int(c["chapter"]): c.get("topics", []) for c in data}

    def narration(self):
        """narration.md → ({カード名: 原稿}, {読み替え})。読み替えには用語集の読みも入る"""
        f = self.digest / "narration.md"
        if not f.exists():
            die("digest/narration.md がない")
        text = re.sub(r"<!--.*?-->", "", f.read_text(encoding="utf-8"), flags=re.S)
        # 読み替え: プロジェクトの用語集(../digesta.md) < 会議フォルダの用語集(digesta.md) < narration.md の「## 読み」
        cards, yomi = {}, {k: r["読み"] for k, r in glossary_terms(self).items() if r.get("読み")}
        for name, body in re.findall(r"^## +(\S+)[^\n]*\n(.*?)(?=^## |\Z)", text, re.S | re.M):
            if name == "読み":
                for k, v in re.findall(r"^[-*] *(.+?) *[:=>→]+ *(.+?) *$", body, re.M):
                    yomi[k] = v
            else:
                cards[name] = " ".join(body.split())
        # 自己紹介(## intro)は、オープニングのナレーションの頭で読む。書いた回だけ入る
        if "intro" in cards:
            intro = cards.pop("intro")
            cards = {"opening": (intro + " " + cards.get("opening", "")).strip(), **{k: v for k, v in cards.items() if k != "opening"}}
            self.has_intro = True
        return cards, yomi


# ---------- 準備 ----------
def fetch_font(gdir, fn):
    """google/fonts の ofl/<gdir>/<fn> を FONT_CACHE に取る"""
    p = FONT_CACHE / fn
    if p.exists() and p.stat().st_size > 100_000:
        return p
    for _ in range(3):
        try:
            urllib.request.urlretrieve(f"https://raw.githubusercontent.com/google/fonts/main/ofl/{gdir}/{urllib.parse.quote(fn)}", p)
        except Exception:
            pass
        if p.exists() and p.stat().st_size > 100_000:
            return p
    die(f"フォントを取得できない: {fn}")


def instance_font(src, dst, family, weight):
    """可変フォント src から、太さ weight の静的なフォントを dst に作る。
    字幕(libass)は可変フォントを読まないので、静的なファイルにして名前(family + 太さの名前)を付け直す"""
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer
    sub = {100: "Thin", 200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium", 600: "SemiBold", 700: "Bold", 800: "ExtraBold", 900: "Black"}[int(weight)]
    f = instancer.instantiateVariableFont(TTFont(src), {"wght": int(weight)})
    name, ps = f["name"], family.replace(" ", "") + "-" + sub
    for nid in (16, 17, 21, 22, 25):
        name.removeNames(nameID=nid)
    rib = sub in ("Regular", "Bold")  # 1/2 の名前は Regular / Bold / Italic / Bold Italic だけ。ほかの太さは family に含める
    for nid, val in {1: family if rib else f"{family} {sub}", 2: sub if rib else "Regular", 4: f"{family} {sub}", 6: ps, 16: family, 17: sub}.items():
        name.setName(val, nid, 3, 1, 0x409); name.setName(val, nid, 1, 0, 0)
    f["OS/2"].usWeightClass = int(weight)
    f["OS/2"].fsSelection = (f["OS/2"].fsSelection & ~0b1100001) | (0b100000 if sub == "Bold" else 0b1000000 if sub == "Regular" else 0)
    f["head"].macStyle = 1 if sub == "Bold" else 0
    f.save(dst)


def ensure_fonts(fonts):
    """style.yaml の fonts を FONT_CACHE に揃える。値は [google/fonts のフォルダ, family, 太さ] か、
    [フォルダ, family, 太さ, 可変フォントのファイル名](google/fonts に可変フォントしかないとき。その太さの静的なファイルを作る)"""
    FONT_CACHE.mkdir(parents=True, exist_ok=True)
    for fn, (gdir, fam, w, *var) in fonts.items():
        p = FONT_CACHE / fn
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
        if f.name not in ("fonts.css", "episode.js", "icons.js", "slide.html", "overlay.html", "diagram.js") and not (ep.style_dir / f.name).exists():
            f.unlink()
    for f in ep.style_dir.iterdir():
        if not (ep.lib / f.name).exists() or (ep.lib / f.name).read_bytes() != f.read_bytes():
            shutil.copy(f, ep.lib / f.name)
    if not (ep.style_dir / "slide.html").exists():  # 録画がない話題のスライド。スタイルに無ければ共通の雛形を使う
        shutil.copy(SKILL / "assets/slide.html", ep.lib / "slide.html")
    if not (ep.style_dir / "overlay.html").exists():
        shutil.copy(SKILL / "assets/overlay.html", ep.lib / "overlay.html")
    diagram = (SKILL / "assets/diagram.js").read_bytes()
    if ep.portrait:
        # 縦型だけ図解のはみ出し検査を画面に合わせ、横型の描画キャッシュを維持する
        diagram = diagram.replace(b"r.bottom > 756 || r.right > 1344", b"r.bottom > innerHeight || r.right > innerWidth")
    if not (ep.lib / "diagram.js").exists() or (ep.lib / "diagram.js").read_bytes() != diagram:
        (ep.lib / "diagram.js").write_bytes(diagram)
    css = "".join(f'@font-face{{font-family:"{fam}";font-weight:{w};src:url("{(FONT_CACHE / fn).as_uri()}")}}\n' for fn, (_, fam, w, *_) in ep.fonts.items())
    (ep.lib / "fonts.css").write_text(css, encoding="utf-8")
    # 会議ごとの追加イラスト: icons.<style>.js があればそれを、なければ icons.js を lib/icons.js として使う
    icons = ep.digest / "icons.js"
    if not icons.exists():
        icons.write_text("// この会議だけの追加イラスト。書き方は skill の references/grareco-guide.md を参照\nObject.assign(ICONS, {\n});\n", encoding="utf-8")
    src_icons = icon_source(ep)
    if not (ep.lib / "icons.js").exists() or (ep.lib / "icons.js").read_bytes() != src_icons.read_bytes():
        shutil.copy(src_icons, ep.lib / "icons.js")
    parts = [f.read_bytes() for f in sorted(ep.style_dir.iterdir()) if f.name not in ("style.yaml", "grareco-base.html")] + [src_icons.read_bytes(), css.encode(), diagram]
    if ep.portrait:
        cards = SKILL / "assets/cards-portrait.html"
        shutil.copy(cards, ep.lib / "cards.html")
        slides = (SKILL / "assets/slide.html").read_text(encoding="utf-8")
        portrait = (SKILL / "assets/portrait.css").read_text(encoding="utf-8")
        (ep.lib / "slide.html").write_text(slides.replace("</style>", portrait + "</style>"), encoding="utf-8")
        parts.extend([ep.size, cards.read_bytes(), slides, portrait, ep.style.get("accent"), ep.style.get("subtitle_font")])
    if with_episode and (ep.digest / "episode.yaml").exists():
        e = ep.episode()
        (ep.lib / "episode.js").write_text("const EP = " + json.dumps(e, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8")
    return sha(*parts)


def ep_slice(e, kind, ch=None):
    """カードや枠が実際に使う項目だけを取り出す。ここが変わったときだけ、そのカードや枠を作り直す"""
    chs = e["chapters"]
    head = [e.get(k) for k in ("label", "number", "badge")]
    c = chs[ch - 1] if ch else {}
    pick = lambda keys: {k: c.get(k) for k in keys}
    if kind == "frame":
        return [head, [[x.get(k) for k in ("n", "short", "who", "title", "color")] for x in chs], pick(("who", "title", "sub", "color", "face", "deco", "topics", "char"))]
    if kind == "opening":
        return [head, e.get("series"), e.get("date"), e.get("opening_bubble"), [[x.get(k) for k in ("n", "who", "title", "color", "face", "deco", "char")] for x in chs]]
    # カードのフッターに番号とシリーズ名が出るので、どのカードもそれを含める
    foot = [head, e.get("series")]
    if kind == "chapter":
        return [foot, pick(("n", "who", "title", "sub", "sub_card", "color", "face", "deco", "char"))]
    if kind == "recap":
        return [foot, pick(("n", "who", "color", "face", "deco", "recap", "recap_title", "char"))]
    if kind == "ending":
        return [foot, e.get("ending")]
    return [foot, e.get("outro"), e.get("credit")]


def cmd_init(ep, a):
    ep.digest.mkdir(exist_ok=True); ep.work.mkdir(exist_ok=True)
    tpl = SKILL / "assets/templates"
    if not ep.digesta_local.exists() and not (ep.digest / "rules.md").exists():
        shutil.copy(tpl / "digesta-meeting.md", ep.digesta_local); print("作成:", ep.digesta_local, "(この会議の設定・ルール・用語集)")
    if not ep.digesta.exists() and not (ep.root.parent / "digest-rules.md").exists():
        shutil.copy(tpl / "digesta.md", ep.digesta); print("作成:", ep.digesta, "(プロジェクト共通の設定・ルール・用語集)")
    sync_lib(ep, with_episode=False)
    v = ep.media(VIDEO_EXT + AUDIO_EXT, required=False)
    if v is None:
        print("録画: なし。議事録と画像は文字起こしやメモから作れる。動画は、cuts.yaml の話題に clips の代わりに slide を書けば、スライドとナレーションで作れる")
        import_transcripts(ep)
        print("次: 素材とルールを読んでから、minutes.md / grareco.html / episode.yaml / cuts.yaml / narration.md を書く")
        return
    info = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate", "-of", "json", str(v)]))
    vs = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    print(f"録画: {v.name} / {ts(float(info['format']['duration']))}" + (f" / {vs['width']}x{vs['height']} / {vs['r_frame_rate']} fps" if vs else " / 音声のみ(動画は作れない。議事録とグラレコは作れる)"))
    wav = ep.work / "audio16k.wav"
    if not wav.exists():
        run(["ffmpeg", "-v", "error", "-y", "-i", v, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav]); print("作成: digest/work/audio16k.wav")
    import_transcripts(ep)
    print("次: 素材とルールを読んでから、minutes.md / grareco.html / episode.yaml / cuts.yaml / narration.md を書く")


def import_transcripts(ep):
    """文字起こしや会議メモ(docx / vtt / srt / txt / md)を digest/work/transcript_*.md に取り込む"""
    found, skipped = [], []
    caps = {p.stem for p in ep.root.iterdir() if p.suffix.lower() in (".vtt", ".srt")}
    for f in sorted(ep.root.iterdir()):
        ext, dst = f.suffix.lower(), ep.work / f"transcript_{len(found) + 1}.md"
        if ext == ".docx" and f.stem in caps:
            # Teams などは同じ文字起こしを docx と vtt で出す。docx は話者の連続をまとめて時刻を落とすので、時刻と話者が残る vtt を使う
            skipped.append(f.name); continue
        if ext == ".docx" and shutil.which("pandoc"):
            if not dst.exists():
                run(["pandoc", f, "-t", "markdown", "--wrap=none", "-o", dst])
        elif ext in (".vtt", ".srt"):
            if not dst.exists():
                dst.write_text(caption_to_md(f.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
        elif ext in (".txt", ".md") and f.name.lower() not in ("readme.md", "todo.md", "digesta.md"):
            if not dst.exists():
                shutil.copy(f, dst)
        else:
            continue
        found.append(f"{dst.relative_to(ep.root)} ← {f.name}")
    if skipped:
        print("同じ名前の vtt / srt があるので取り込まない(vtt / srt のほうが時刻と話者が残る): " + ", ".join(skipped))
    if found:
        print("文字起こし・メモ:\n  " + "\n  ".join(found))
    else:
        print("文字起こしが見つからない。全編をローカルで起こすなら: uv run asr.py full <dir>(Intel Mac では録画時間より長くかかる)")


def caption_to_md(text):
    """vtt / srt の字幕を「[時:分:秒] 話者: 発言」の行にまとめる(同じ話者の連続は1行にする)"""
    out, cur = [], None
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        m = re.search(r"(\d{1,2}):(\d{2}):(\d{2})[.,]\d+ *--> ", block) or re.search(r"()(\d{2}):(\d{2})[.,]\d+ *--> ", block)
        if not m:
            continue
        t = f"{int(m.group(1) or 0):02d}:{m.group(2)}:{m.group(3)}"
        body = " ".join(l.strip() for l in block[m.end():].split("\n")[1:] if l.strip())
        body = re.sub(r"</?[^>]+>", lambda x: (x.group(0)[3:-1] + ": ") if x.group(0).startswith("<v ") else "", body).strip()
        if not body:
            continue
        sp = re.match(r"^([^::]{1,30})[::] *(.*)$", body)
        who, say = (sp.group(1), sp.group(2)) if sp else ("", body)
        if cur and cur[1] == who and len(cur[2]) < 400:
            cur[2] += " " + say
        else:
            cur = [t, who, say]; out.append(cur)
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
        shutil.copy(src, ep.doc("minutes", "md")); print("出力:", ep.doc("minutes", "md"))
    if fmt in ("docx", "both"):
        if not shutil.which("pandoc"):
            die("docx の出力には pandoc が必要(brew install pandoc)")
        run(["pandoc", src, "-f", "gfm", "-o", ep.doc("minutes", "docx"), "--reference-doc", SKILL / "assets/reference.docx"])
        print("出力:", ep.doc("minutes", "docx"))


def cmd_sheet(ep, a):
    ep.need_digest()
    v, d = ep.video, dur_of(ep.video)  # 音声のみの録画では使えない
    tmp = ep.work / "sheet"; tmp.mkdir(exist_ok=True)
    for f in tmp.glob("*.jpg"):
        f.unlink()
    times = list(range(a.step // 2, int(d), a.step))
    for t in times:
        run(["ffmpeg", "-v", "error", "-ss", t, "-i", v, "-frames:v", "1", "-vf",
             f"scale=640:-1,drawtext=text='{t // 60}m{t % 60:02d}s ({t}s)':fontcolor=yellow:fontsize=30:box=1:boxcolor=black@0.7:x=8:y=8", "-y", tmp / f"{t:05d}.jpg"])
    cols = 4
    run(["ffmpeg", "-v", "error", "-pattern_type", "glob", "-i", str(tmp / "*.jpg"), "-vf", f"tile={cols}x{math.ceil(len(times) / cols)}", "-frames:v", "1", "-y", ep.work / "sheet.jpg"])
    shutil.rmtree(tmp)
    print(f"{len(times)} フレーム → {ep.work / 'sheet.jpg'}")


def cmd_grid(ep, a):
    ep.need_digest()
    for t in a.args:
        out = ep.work / f"grid_{float(t):g}.jpg"
        run(["ffmpeg", "-v", "error", "-ss", t, "-i", ep.video, "-frames:v", "1", "-vf", "drawgrid=w=100:h=100:t=1:c=red@0.6", "-y", out])
        print(out, "(赤線は 100px 間隔。crop は 幅:高さ:左:上)")


def cmd_crop(ep, a):
    """画面共有の領域を自動で検出する。録画は「左に共有画面、右に参加者タイル、上下に黒帯」が多いので、
    黒い列・行の割合から共有画面の矩形を求め、crop(幅:高さ:左:上)を出す。grid で目視するより速い"""
    ep.need_digest()
    from PIL import Image, ImageDraw
    for t in a.args:
        raw = ep.work / f"crop_{float(t):g}.png"
        run(["ffmpeg", "-v", "error", "-ss", t, "-i", ep.video, "-frames:v", "1", "-y", raw])
        im = Image.open(raw).convert("L"); W, H = im.size; px = im.load()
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
        row = [sum(dark(px[x, y]) for x in range(x0, x1, 4)) / max(1, (x1 - x0) / 4) for y in range(H)]
        ys = [y for y in range(H) if row[y] < 0.9]
        y0, y1 = (ys[0], ys[-1] + 1) if ys else (0, H)
        # 検出した矩形をそのまま使う。16:9 でなければ動画にするときに白い余白で埋める(crop_filter)ので、
        # ここで 16:9 に詰めない(4:3 のスライドの上下や、共有画面の端が切れるため)
        w, h, y = (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2, y0
        crop = f"{w}:{h}:{x0}:{y}"
        pv = Image.open(raw).convert("RGB"); d = ImageDraw.Draw(pv); d.rectangle([x0, y, x0 + w, y + h], outline=(255, 0, 0), width=4)
        pv.thumbnail((960, 540)); pv.save(raw)
        print(f"{float(t):g}s: 共有画面 x={x0}〜{x1} y={y0}〜{y1} → crop: '{crop}'  (確認用 {raw})")
    print("章の切り抜きは episode.yaml の chapters[].crop に、途中で変わるなら cuts.yaml の clips[].crop に書く。共有なし(タイルだけ)なら書かない")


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


# ---------- ブラウザ ----------
def browser(w=1920, h=1080, scale=1, **kw):
    from playwright.sync_api import sync_playwright
    p = sync_playwright().start()
    try:
        b = p.chromium.launch()
    except Exception:
        # Playwright の版に合う Chromium が未取得のとき、キャッシュ済みの headless shell で代用する
        cands = sorted(Path.home().glob("Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell")) + \
            sorted(Path.home().glob(".cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"))
        if not cands:
            die("Chromium がない。次を実行する: uv run --with playwright playwright install chromium-headless-shell")
        b = p.chromium.launch(executable_path=str(cands[-1]))
    return p, b, new_page(b, w, h, scale, **kw)


def new_page(b, w=1920, h=1080, scale=1, **kw):
    pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=scale, **kw)
    pg.on("pageerror", lambda e: print("pageerror:", e))
    return pg


# ---------- 記事の画面と図(録画がない回のスライド素材) ----------
def web_url(u):
    if not re.match(r"https?://", u or ""):
        die(f"URL は http(s):// で始まるものだけ: {u!r}")
    return u


_HOST_OK = {}


def public_host(host):
    """host が公開アドレスだけに名前解決されるか。プライベート・ループバック・リンクローカルなどを 1 つでも含むか、名前解決できなければ False"""
    if host not in _HOST_OK:
        try:
            ips = {ipaddress.ip_address(x[4][0].split("%")[0]) for x in socket.getaddrinfo(host, None)}
        except (OSError, UnicodeError, ValueError):
            ips = set()
        ips = {getattr(ip, "ipv4_mapped", None) or ip for ip in ips}
        _HOST_OK[host] = bool(ips) and all(ip.is_global and not ip.is_multicast for ip in ips)
    return _HOST_OK[host]


def canon_url(u):
    """URL を、判定する Python と接続する Playwright(WHATWG の URL)とで読み方がずれない形に組み立て直す。ずれうる URL は None。
    \\ ・制御文字・空白・非 ASCII を含むもの、ホスト部分に @(ユーザー情報)や % があるもの、
    WHATWG が IPv4 として読むが Python では読めない数字のホスト(0x7f.1 / 2130706433 / 0127.0.0.1 など)は止める"""
    if not u or any(c == "\\" or ord(c) <= 0x20 or ord(c) >= 0x7F for c in u):
        return None
    s = urllib.parse.urlsplit(u)
    if s.scheme not in ("http", "https") or "@" in s.netloc or "%" in s.netloc:
        return None
    try:
        host, port = s.hostname, s.port
    except ValueError:
        return None
    if not host:
        return None
    if ":" in host:
        try:
            host = f"[{ipaddress.IPv6Address(host).compressed}]"
        except ValueError:
            return None
    else:
        labels = host.split(".")
        if labels[-1] == "" and len(labels) > 1:
            labels = labels[:-1]
        if re.fullmatch(r"0x[0-9a-f]*|[0-9]+", labels[-1]):  # WHATWG は最後のラベルが数字なら IPv4 として読む
            try:
                host = str(ipaddress.IPv4Address(".".join(labels)))
            except ValueError:
                return None
    return urllib.parse.urlunsplit((s.scheme, host + (f":{port}" if port is not None else ""), s.path, s.query, ""))


def guard_web(pg, url):
    """記事のページから、内部向けのアドレス(プライベート・ループバック・リンクローカルなど)へのリクエストを止める。利用者が指定した記事のホストだけは許す。
    Playwright の route はリダイレクト先では呼ばれないので、リダイレクトは route の中で 1 段ずつ追い、行き先ごとに確かめる。WebSocket は止める。
    URL は canon_url で組み立て直し、確かめた URL そのものを取りに行く(Python と Playwright で URL の読み方がずれてすり抜けないように)。
    route はページではなくコンテキストにかける(ページの JS が開いたポップアップも同じコンテキストに入る)。
    記事の URL のリダイレクトは先に解決し、最後の URL を返す(開く URL と実際の URL をそろえ、記事の相対パスがずれないようにする)"""
    allow = urllib.parse.urlsplit(canon_url(url) or "").hostname

    def follow(fetch, u):
        for _ in range(10):
            c = canon_url(u)
            host = c and urllib.parse.urlsplit(c).hostname
            if not host or not (host == allow or public_host(host)):
                print(f"止めた(内部向けのアドレス、または読み方がずれうる URL): {u}")
                return None, u
            u = c
            r = fetch(u)
            loc = r.headers.get("location")
            if not (300 <= r.status < 400 and loc):
                return r, u
            u = urllib.parse.urljoin(u, loc)
        return None, u

    def handle(route):
        u = route.request.url
        if not u.startswith(("http://", "https://")):
            return route.continue_()  # data: / blob: はネットワークに出ない
        try:
            r, _ = follow(lambda x: route.fetch(url=x, max_redirects=0), u)
        except Exception:
            return route.abort()
        return route.fulfill(response=r) if r else route.abort("blockedbyclient")

    r, final = follow(lambda x: pg.request.get(x, max_redirects=0, timeout=60000), url)
    if r is None:
        die(f"記事の URL が内部向けのアドレスへリダイレクトされる: {final}")
    pg.context.route("**/*", handle)
    # WebSocket は connect_to_server() を呼ばなければサーバーにつながらない(close() は sync で戻らないことがあるので呼ばない)
    pg.context.route_web_socket("**/*", lambda ws: None)
    return final


def media_name(name):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name or ""):
        die(f"名前は英数字と _ - だけ: {name!r}")
    return name


def cmd_shot(ep, a):
    """記事のページを開き、最初の画面(1280x800、2 倍の解像度)を digest/media/<名前>.png に撮る。スライドの kind: shot に使う"""
    if len(a.args) != 2:
        die("usage: digest.py shot <会議> <名前> <URL>")
    name, url = media_name(a.args[0]), web_url(a.args[1])
    md = ep.digest / "media"; md.mkdir(parents=True, exist_ok=True)
    p, b, pg = browser(1280, 800, 2, service_workers="block")  # Service Worker からのリクエストは route を通らない
    try:
        pg.goto(guard_web(pg, url), wait_until="load", timeout=60000)
        pg.wait_for_timeout(2500)
        # 大きなバナーで題名が画面の外にあることがある。記事の h1 が上の方に来るようにスクロールする
        pg.evaluate("""() => { const t = (document.querySelector('meta[property="og:title"]') || {}).content || document.title;
          const hs = [...document.querySelectorAll('h1, h2')].filter((x) => x.textContent.trim().length > 4);
          const h = hs.find((x) => t.includes(x.textContent.trim().slice(0, 12))) || document.querySelector('article h1, main h1, h1');
          if (h) window.scrollTo(0, Math.max(0, h.getBoundingClientRect().top + window.scrollY - 140)); }""")
        pg.wait_for_timeout(800)
        dst = md / f"{name}.png"
        pg.screenshot(path=str(dst))
        print(f"撮影: {dst.relative_to(ep.digest)}(題名: {pg.title()})")
    finally:
        b.close(); p.stop()


def cmd_figures(ep, a):
    """記事の本文の画像(幅 300px 以上)と og:image を digest/media/<名前>_NN.<拡張子> に取り出し、番号つきの一覧画像 <名前>_sheet.jpg を作る。
    gif(動く画像)はそのまま、動く webp / png は gif にする。取れない画像(svg など)は、ページ上の見た目を撮る"""
    import io

    from PIL import Image, ImageDraw
    if len(a.args) != 2:
        die("usage: digest.py figures <会議> <名前> <URL>")
    name, url = media_name(a.args[0]), web_url(a.args[1])
    md = ep.digest / "media"; md.mkdir(parents=True, exist_ok=True)
    p, b, pg = browser(1280, 900, 1, service_workers="block")  # Service Worker からのリクエストは route を通らない
    got = []
    # 画像は取り直さず、ブラウザが読み込んだレスポンスの中身を使う(ページが指す任意の URL へ、こちらから別にリクエストを出さない)。
    # リダイレクトされた画像は、元の URL でも引けるようにする
    loaded = {}

    def on_response(r):
        if r.request.resource_type == "image" and r.ok:
            q = r.request
            while q:
                loaded.setdefault(q.url, r); q = q.redirected_from

    pg.on("response", on_response)
    try:
        pg.goto(guard_web(pg, url), wait_until="load", timeout=60000)
        pg.evaluate("async () => { for (let y = 0; y < document.body.scrollHeight; y += 600) { window.scrollTo(0, y); await new Promise((r) => setTimeout(r, 150)); } window.scrollTo(0, 0); }")
        pg.wait_for_timeout(1500)
        found = pg.evaluate("""async () => {
          const root = document.querySelector('article') || document.querySelector('main') || document.body;
          const all = [...root.querySelectorAll('img')];
          const m = document.querySelector('meta[property="og:image"]');
          let og = '';
          if (m && m.content) {  // og:image はページが読み込まないので、ページの中で読み込ませる
            try { og = new URL(m.content, location.href).href; } catch (e) {}
            if (og) await new Promise((r) => { const im = new Image(); im.onload = im.onerror = r; im.src = og; setTimeout(r, 15000); });
          }
          const list = all.map((im, i) => ({ i, src: im.currentSrc || im.src, alt: im.alt || '', w: im.naturalWidth, h: im.naturalHeight }))
            .filter((x) => x.w >= 300 && x.h >= 150);
          return { og, list };
        }""")
        pg.wait_for_timeout(300)
        items = ([{"i": -1, "src": found["og"], "alt": "og:image", "w": 0, "h": 0}] if found["og"] else []) + found["list"]
        seen = set()
        for x in items:
            src = x["src"]
            if not src or src in seen or not re.match(r"https?://", src):
                continue
            seen.add(src)
            n = "og" if x["i"] < 0 else f"{len([g for g in got if g[0] != 'og']) + 1:02d}"
            data = None
            if src in loaded:
                try:
                    data = loaded[src].body()
                except Exception:
                    pass
            dst = None
            if data:
                try:
                    im = Image.open(io.BytesIO(data))
                    if im.format == "GIF":
                        dst = md / f"{name}_{n}.gif"; dst.write_bytes(data)
                    elif getattr(im, "is_animated", False):
                        dst = md / f"{name}_{n}.gif"; im.save(dst, save_all=True, loop=0)
                    else:
                        dst = md / f"{name}_{n}.png"; im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(dst)
                except Exception:
                    dst = None
            if dst is None and x["i"] >= 0:  # 取れない画像は、ページ上の見た目を撮る
                try:
                    root = pg.locator("article").first if pg.locator("article").count() else (pg.locator("main").first if pg.locator("main").count() else pg.locator("body"))
                    dst = md / f"{name}_{n}.png"
                    root.locator("img").nth(x["i"]).screenshot(path=str(dst))
                except Exception:
                    dst = None
            if dst:
                got.append((n, dst, x["alt"]))
    finally:
        b.close(); p.stop()
    if not got:
        print("画像なし"); return
    tw, th, cols = 400, 260, 3
    rows_ = math.ceil(len(got) / cols)
    sheet = Image.new("RGB", (cols * tw, rows_ * (th + 30)), "white")
    dr = ImageDraw.Draw(sheet)
    for k, (n, f, alt) in enumerate(got):
        im = Image.open(f); im.seek(0); im = im.convert("RGB"); im.thumbnail((tw - 10, th - 10))
        x0, y0 = (k % cols) * tw, (k // cols) * (th + 30)
        sheet.paste(im, (x0 + 5, y0 + 5)); dr.text((x0 + 8, y0 + th + 4), f"{n}  {Image.open(f).size[0]}x{Image.open(f).size[1]}", fill="black")
    sheet.save(md / f"{name}_sheet.jpg", quality=85)
    for n, f, alt in got:
        im = Image.open(f)
        print(f"{f.relative_to(ep.digest)}  {im.size[0]}x{im.size[1]}{'  (動く)' if getattr(im, 'is_animated', False) else ''}  alt: {alt[:60]}")
    print(f"一覧: {(md / f'{name}_sheet.jpg').relative_to(ep.digest)}")


# ---------- 画像 ----------
def cmd_image(ep, a):
    ep.need_digest()
    src = ep.grareco_src
    if not src.exists():
        die(f"digest/grareco.html(または grareco.{ep.cfg['style']}.html)がない。digest/lib/grareco-base.html をコピーして書く")
    sync_lib(ep, with_episode=False)
    ep.out.mkdir(exist_ok=True)
    p, b, pg = browser()
    pg.goto(src.as_uri()); pg.wait_for_function("window.READY === true", timeout=30000)
    w, h = pg.evaluate("[document.body.offsetWidth, document.body.offsetHeight]")  # body に指定した設計サイズ
    pg.close()
    for size, px in (("4k", 3840), ("1920", 1920)):
        pg = new_page(b, w, h, px / w)  # 設計サイズと同じビューポートで開き直す(レイアウトがビューポート基準のため)
        if size == "4k":
            pg.on("console", lambda m: print("  console:", m.text))
        pg.goto(src.as_uri()); pg.wait_for_function("window.READY === true", timeout=30000)
        if size == "4k":
            sw, sh = pg.evaluate("[document.documentElement.scrollWidth, document.documentElement.scrollHeight]")
            if sw > w or sh > h:
                print(f"注意: 内容がはみ出している(本体 {w}x{h} に対して {sw}x{sh})。文字量かサイズを調整する")
        pg.screenshot(path=str(ep.image(size))); pg.close()
        print("出力:", ep.image(size))
    if getattr(a, "split", False):
        split_panels(ep, b, src, w, h)
    b.close(); p.stop()


def split_panels(ep, b, src, w, h):
    """章ごとのパネルを 16:9 の画像に切り出す。パネルの要素(.panel か main > section)を白地の 16:9 枠の中央に収める"""
    pg = new_page(b, w, h, 2)
    pg.goto(src.as_uri()); pg.wait_for_function("window.READY === true", timeout=30000)
    rects = pg.evaluate("""() => [...document.querySelectorAll('main > section, .panel')].filter((e, i, a) => a.indexOf(e) === i).map(e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })""")
    m = re.match(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", pg.evaluate("getComputedStyle(document.body).backgroundColor") or "")
    bg = "0x%02x%02x%02x" % tuple(int(v) for v in m.groups()) if m else "white"
    out = []
    pg.evaluate("""() => { window.__panels = [...document.querySelectorAll('main > section, .panel')].filter((e, i, a) => a.indexOf(e) === i);
      window.__others = [...document.querySelectorAll('header, footer, body > *:not(main)')]; }""")
    for i, (x, y, pw, ph) in enumerate(rects, 1):
        pg.evaluate(f"""() => {{ window.__panels.forEach((e, k) => e.style.visibility = k === {i - 1} ? 'visible' : 'hidden'); window.__others.forEach(e => e.style.visibility = 'hidden'); }}""")
        # パネルを含む 16:9 の矩形(余白付き)。ページからはみ出す分は画像側で白く埋める
        pad = 24
        cw, chh = pw + pad * 2, ph + pad * 2
        if cw / chh < 16 / 9:
            cw = chh * 16 / 9
        else:
            chh = cw * 9 / 16
        cx, cy = x + pw / 2 - cw / 2, y + ph / 2 - chh / 2
        tmp = ep.work / f"panel_{i}.png"
        pg.screenshot(path=str(tmp), clip={"x": max(0, cx), "y": max(0, cy), "width": min(cw, w - max(0, cx)), "height": min(chh, h - max(0, cy))})
        dst = ep.out / f"{ep.name}_{ep.NAMES['image']}_{ep.NAMES['chapter']}{i}.png"
        run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-vf", f"pad={int(cw * 2)}:{int(chh * 2)}:(ow-iw)/2:(oh-ih)/2:color={bg},scale=1920:1080", dst])
        tmp.unlink(); out.append(dst)
    pg.evaluate("() => { window.__panels.concat(window.__others).forEach(e => e.style.visibility = ''); }")
    pg.close()
    print(f"分割: {len(out)} 枚 → " + ", ".join(p.name for p in out))


# ---------- ナレーション ----------
ENV_DIRS = []  # .env を探すディレクトリ(会議 → プロジェクト → 実行した場所)。main で設定する


def dotenv_value(path, name):
    """.env 形式のファイルから name の値を読む(KEY=VALUE、export 付き、引用符、# コメントに対応)"""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(rf"^\s*(?:export\s+)?{re.escape(name)}\s*=\s*(.*?)\s*$", line)
        if m:
            v = m.group(1)
            if v[:1] in "'\"" and v[-1:] == v[:1]:
                return v[1:-1]
            return re.sub(r"\s+#.*$", "", v)
    return None


def gemini_key_source():
    """Gemini の API キーと、その出どころ(表示用。キー本体は表示しない)を返す。
    優先順: 会議の .env → プロジェクトの .env → 実行した場所の .env → 環境変数 → ~/.config/digesta/gemini.env"""
    seen = []
    for d in ENV_DIRS:
        f = d / ".env"
        if f in seen or not f.is_file():
            continue
        seen.append(f)
        for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            v = dotenv_value(f, name)
            if v:
                return v, f"{f}({name})"
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        if os.environ.get(name):
            return os.environ[name], f"環境変数 {name}"
    for f in (Path.home() / ".config/digesta/gemini.env",):
        if f.is_file():
            # キーだけの行でも、GEMINI_API_KEY=... の形でも読む。# で始まる行(古いキーのメモなど)と空行は飛ばす
            v = dotenv_value(f, "GEMINI_API_KEY")
            if not v:
                lines = [l.strip() for l in f.read_text(encoding="utf-8", errors="replace").splitlines()]
                lines = [l for l in lines if l and not l.startswith("#")]
                v = lines[0].strip("'\"") if lines else None
            return v, str(f)
    return None, None


def gemini_key():
    k, src = gemini_key_source()
    if not k:
        die("Gemini の API キーがない。プロジェクトか会議のフォルダの .env に GEMINI_API_KEY=... と書く(~/.config/digesta/gemini.env でもよい)。中身は表示しないこと")
    # 改行や空白を含むキーをそのまま送ると、HTTP ライブラリがエラー文の中にキー本体を表示してしまう。ここで止める
    if re.search(r"\s", k) or len(k) < 20:
        die(f"Gemini の API キーの形式がおかしい({src})。1 行に 1 つのキーだけを書く(コメント行は # で始める)。中身は表示しないこと")
    return k


def gemini_audio(body, what):
    req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/interactions", data=json.dumps(body).encode(),
                                 headers={"x-goog-api-key": gemini_key(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        die(f"{what} HTTP {e.code}: {e.read().decode()[:600]}")
    audio = [c for s in res.get("steps", []) if s.get("type") == "model_output" for c in s.get("content", []) if c.get("type") == "audio"]
    if not audio:
        die(f"{what}: 音声が返ってこなかった: " + json.dumps(res, ensure_ascii=False)[:600])
    return base64.b64decode(audio[-1]["data"])


def tts(ep, text, dst, voice=None):
    c, eng = ep.cfg, ep.cfg["narration"]
    if eng == "gemini":
        ep.need_external("Gemini TTS のナレーション")
        dst.write_bytes(gemini_audio({
            "model": c["gemini_tts_model"],
            "input": [{"type": "user_input", "content": [{"type": "text", "text": text, "annotations": [{"type": "speech_metadata", "style": c["voice_style"]}]}]}],
            "response_format": {"type": "audio", "mime_type": "audio/wav"},
            "generation_config": {"speech_config": [{"voice": voice or c["voice"]}]}}, "Gemini TTS"))
    elif eng == "voicevox":
        vv, sp = "http://127.0.0.1:50021", c["voicevox_speaker"]
        try:
            q = urllib.parse.urlencode({"text": text, "speaker": sp})
            with urllib.request.urlopen(urllib.request.Request(f"{vv}/audio_query?{q}", method="POST"), timeout=60) as r:
                query = json.load(r)
        except urllib.error.URLError:
            die("VOICEVOX エンジンに繋がらない。起動する: docker run -d --name voicevox_digesta -p 127.0.0.1:50021:50021 voicevox/voicevox_engine:cpu-latest")
        query.update({"speedScale": 1.08, "intonationScale": 1.15, "prePhonemeLength": 0.05, "postPhonemeLength": 0.1, "outputSamplingRate": 48000})
        print("   読み:", query["kana"])
        req = urllib.request.Request(f"{vv}/synthesis?speaker={sp}", data=json.dumps(query).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            dst.write_bytes(r.read())
    elif eng == "say":
        run(["say", "-v", c["say_voice"], "-r", "185", "--data-format=LEI16@48000", "-o", dst, text])
    else:
        die(f"narration の値が不正: {eng}")


def narr_key(ep, text):
    c = ep.cfg
    return sha(c["narration"], c["voice"], c["voice_style"], c["gemini_tts_model"], c["voicevox_speaker"], c["say_voice"], text)


def apply_yomi(text, yomi):
    """長い語から順に読み替える。英字で始まる/終わる語は、前後が英字のとき(単語の途中)は置き換えない(OpenAI の AI など)"""
    for k in sorted(yomi, key=len, reverse=True):
        pat = ("(?<![A-Za-z])" if k[:1].isascii() and k[:1].isalpha() else "") + re.escape(k) + ("(?![A-Za-z])" if k[-1:].isascii() and k[-1:].isalpha() else "")
        text = re.sub(pat, lambda m, v=yomi[k]: v, text)
    return text


def cmd_narration(ep, a, quiet=False):
    ep.need_digest()
    if ep.cfg["narration"] == "none":
        if not quiet:
            print("narration: none(ナレーションなし)")
        return {}
    if ep.cfg["narration"] == "voicevox" and not ep.cfg["credit"]:
        die("VOICEVOX は規約でクレジット表記が必要。digesta.md の設定に credit: ナレーション VOICEVOX:キャラ名 を書く")
    cards, yomi = ep.narration()
    nd = ep.work / "narr"; nd.mkdir(exist_ok=True)
    only = set(a.only.split(",")) if getattr(a, "only", None) else None
    made = []
    for name, text in cards.items():
        if name == "ending" and not ep.image("1920").exists():
            continue  # グラレコがないと ending カードは入らないので、使わない音声を作らない(Gemini の呼び出しを 1 回減らす)
        dst, spoken = nd / f"{name}.wav", apply_yomi(text, yomi)
        key = narr_key(ep, spoken)
        if only and name not in only:
            continue
        if a.force or not fresh(dst, key):
            tts(ep, spoken, dst); mark(dst, key); made.append(name)
            print(f"合成: {name:8s} {dur_of(dst):5.2f}s")
    if not quiet or made:
        print(f"ナレーション {len(cards)} 本({ep.cfg['narration']}" + (f" / {ep.cfg['voice']}" if ep.cfg["narration"] == "gemini" else "") + f")。今回合成: {', '.join(made) or 'なし'}")
        if made:
            print("読みの確認: uv run asr.py check-narration <dir>(読み間違いがあれば narration --only 名前 --force で作り直す)")
    return cards


def cmd_voices(ep, a):
    ep.need_digest()
    if ep.cfg["narration"] != "gemini":
        die("声のサンプルは narration: gemini のときだけ")
    cards, yomi = ep.narration()
    text = apply_yomi(" ".join(list(cards.values())[:2]), yomi)
    out = ep.work / "voice_samples"; out.mkdir(exist_ok=True)
    for v in a.args:
        tts(ep, text, out / f"{v}.wav", voice=v)
        print(f"{v:12s} {dur_of(out / f'{v}.wav'):5.1f}s → {out / f'{v}.wav'}")


# ---------- キャラクター画像 ----------
def gemini_image(ep, prompt, dst, src=None):
    """prompt から画像を作る。src(JPEG)を渡すと、その画像を編集する"""
    inp = ([{"type": "image", "data": base64.b64encode(Path(src).read_bytes()).decode(), "mime_type": "image/jpeg"}] if src else []) + [{"type": "text", "text": prompt}]
    body = {"model": ep.cfg["image_model"], "input": inp,
            "response_format": {"type": "image", "mime_type": "image/jpeg", "aspect_ratio": "1:1", "image_size": "1K"}}
    req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/interactions", data=json.dumps(body).encode(),
                                 headers={"x-goog-api-key": gemini_key(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            res = json.load(r)
    except urllib.error.HTTPError as e:
        die(f"Gemini 画像生成 HTTP {e.code}: {e.read().decode()[:600]}")
    imgs = [c for st in res.get("steps", []) if st.get("type") == "model_output" for c in st.get("content", []) if c.get("type") == "image"]
    if not imgs:
        die("Gemini 画像生成: 画像が返ってこなかった: " + json.dumps(res, ensure_ascii=False)[:600])
    dst.write_bytes(base64.b64decode(imgs[-1]["data"]))


def chars_spec(ep):
    """digest/chars.yaml → {名前: プロンプト}。スタイルの共通指示(style.yaml の char_style)を前に付ける"""
    f = ep.digest / "chars.yaml"
    if not f.exists():
        return {}
    data = yaml.safe_load(f.read_text(encoding="utf-8")) or []
    base = ep.style.get("char_style", "")
    out = {}
    for c in data:
        out[c["name"]] = (base + " " + c["prompt"]).strip()
    return out


def cmd_chars(ep, a):
    ep.need_digest()
    spec = chars_spec(ep)
    if not spec:
        die("digest/chars.yaml がない。- {name: 名前, prompt: 見た目とポーズの英文} を並べて書く(人名や会議の内容は書かない)")
    cd = ep.digest / "chars"; cd.mkdir(exist_ok=True)
    only = set(a.only.split(",")) if getattr(a, "only", None) else None
    made = []
    for name, prompt in spec.items():
        if only and name not in only:
            continue
        dst = cd / f"{name}.jpg"
        key = sha("char", ep.cfg["image_model"], prompt)
        if a.force or not fresh(dst, key):
            ep.need_external("Gemini のキャラクター画像生成")
            gemini_image(ep, prompt, dst); mark(dst, key); made.append(name)
            print(f"生成: {name}")
    print(f"キャラクター {len(spec)} 体。今回生成: {', '.join(made) or 'なし'} → {cd}")
    if made:
        print("画像を見て、服装や向きが意図と違えば chars.yaml のプロンプトを直して chars --only 名前 --force")


def char_key(ep, name):
    f = ep.digest / "chars" / f"{name}.jpg"
    return hashlib.sha256(f.read_bytes()).hexdigest()[:16] if name and f.exists() else None


# ---------- ワイプ(ナレーションを喋るキャラクター) ----------
# ベース 1 枚と、口・目だけを変えた差分を Gemini の画像編集で作る。差分はベースと違う部分(口・目)だけを切り取って
# ベースに貼るので、生成のゆらぎで顔や髪が動くことはない。口の形は 5 つ(閉・小・中・大・丸)、目は 3 つ(開・半目・閉)
WIPE_EDIT = ("Edit this image. Keep EVERYTHING else pixel-identical: same character, same pose, same position, same size, same hair, "
             "same clothes, same colors, same line style, same white background, same framing. Change ONLY ")
WIPE_VARIANTS = {
    "m1": "the mouth: the mouth is slightly open as if speaking softly, a small dark opening with a hint of upper teeth. Eyes unchanged.",
    "m2": "the mouth: the mouth is half open as if saying 'e' while talking, showing a little of the upper teeth and the tongue. Eyes unchanged.",
    "m3": "the mouth: the mouth is wide open as if saying 'a' while talking cheerfully, oval open mouth showing upper teeth and tongue. Eyes unchanged.",
    "m4": "the mouth: the mouth is small and rounded open as if saying 'o'. Eyes unchanged.",
    "m5": "the mouth: a small, natural mouth slightly stretched sideways as if softly saying 'i', lips barely parted with only a thin line of upper teeth, same size as the original smile. Not a grin. Eyes unchanged.",
    "m6": "the mouth: the lips are pushed slightly forward into a small narrow opening as if saying 'u'. Eyes unchanged.",
    "half": "the eyes: both eyes are half closed (the middle of a blink), upper eyelids lowered halfway. Mouth unchanged.",
    "blink": "the eyes: both eyes are closed (a gentle blink), drawn as soft downward curved lines. Mouth unchanged.",
}
WIPE_BASE = ("Plain solid pure white background, no text, no frame, no border, no shadow on the background. Bust shot (head and shoulders), "
             "facing the viewer directly, head upright and centered, mouth gently closed with a calm smile, eyes open.")
MOUTHS, EYES = ("m0", "m1", "m2", "m3", "m4", "m5", "m6"), ("open", "half", "blink")
# 母音と口の開き(音量の段 1〜3)→ 口の形。m0 閉、m1 小、m2 中(え)、m3 大(あ)、m4 丸(お)、m5 横に広い(い)、m6 すぼめる(う)
VOWEL_MOUTH = {"a": ("m1", "m3", "m3"), "i": ("m5", "m5", "m5"), "u": ("m6", "m6", "m6"), "e": ("m1", "m2", "m2"), "o": ("m4", "m4", "m4"), "N": ("m0", "m1", "m1")}


def wipe_dir(ep):
    return (ep.root.parent / str(ep.cfg["wipe"])).resolve() if ep.cfg["wipe"] else None


def wipe_key(ep):
    d = wipe_dir(ep)
    f = d / "sprites" / "sprites.key" if d else None
    return f.read_text(encoding="utf-8") if f and f.exists() else None


def cmd_wipe(ep, a):
    d = wipe_dir(ep)
    if not d:
        die("設定 wipe が空。digesta.md の設定に wipe: キャラクターのフォルダ(プロジェクトからの相対。例 wipe/anchor)を書く")
    spec = d / "wipe.yaml"
    if not spec.exists():
        die(f"{spec} がない。prompt: に見た目の英文を書く(画風・性別・年代・髪型・服装。人名や会議の内容は書かない)")
    prompt = (yaml.safe_load(spec.read_text(encoding="utf-8")) or {}).get("prompt", "").strip()
    if not prompt:
        die(f"{spec} の prompt が空")
    base = d / "base.jpg"
    bkey = sha("wipe-base", ep.cfg["image_model"], prompt, WIPE_BASE)
    made = []
    if a.force or not fresh(base, bkey):
        ep.need_external("Gemini のワイプ用キャラクター画像生成")
        gemini_image(ep, prompt + " " + WIPE_BASE, base); mark(base, bkey); made.append("base")
    bh = hashlib.sha256(base.read_bytes()).hexdigest()[:16]
    for name, text in WIPE_VARIANTS.items():
        dst, key = d / f"{name}.jpg", sha("wipe-var", ep.cfg["image_model"], bh, text)
        if a.force or not fresh(dst, key):
            ep.need_external("Gemini のワイプ用キャラクター画像生成")
            gemini_image(ep, WIPE_EDIT + text, dst, src=base); mark(dst, key); made.append(name)
    print(f"ワイプのキャラクター: {d}。今回生成: {', '.join(made) or 'なし'}")
    wipe_sprites(ep, d)
    print(f"差分の確認用: {d / 'sprites' / 'sheet.png'}(口 {len(MOUTHS)} × 目 {len(EYES)}。顔や髪がずれていたら、その差分の jpg と .key を消して wipe をやり直す)")


def wipe_patch_mask(base, var):
    """var のうちベースと違う部分(口や目)のマスク。JPEG のゆらぎで散らばる小さな差は捨て、まとまった差の塊だけを残す"""
    import numpy as np
    from PIL import Image, ImageFilter
    a = np.asarray(base.convert("RGB"), dtype=np.int16); b = np.asarray(var.convert("RGB"), dtype=np.int16)
    diff = (np.abs(a - b).sum(2) > 60).astype(np.float32)
    B = 16  # 16px のブロックごとに差の密度を見る
    h, w = diff.shape[0] // B, diff.shape[1] // B
    dens = diff[:h * B, :w * B].reshape(h, B, w, B).mean((1, 3))
    on = dens > 0.06
    seen, blobs = np.zeros_like(on), []
    for y0 in range(h):  # つながったブロックの塊を集める
        for x0 in range(w):
            if on[y0, x0] and not seen[y0, x0]:
                st, cells = [(y0, x0)], []
                seen[y0, x0] = True
                while st:
                    y, x = st.pop(); cells.append((y, x))
                    for yy in range(y - 1, y + 2):
                        for xx in range(x - 1, x + 2):
                            if 0 <= yy < h and 0 <= xx < w and on[yy, xx] and not seen[yy, xx]:
                                seen[yy, xx] = True; st.append((yy, xx))
                blobs.append(cells)
    if not blobs:
        return None
    big = max(len(c) for c in blobs)
    m = np.zeros((diff.shape[0], diff.shape[1]), np.uint8)
    for cells in blobs:
        if len(cells) < max(2, big * 0.3):
            continue
        ys, xs = [c[0] for c in cells], [c[1] for c in cells]
        m[max(0, (min(ys) - 1) * B):(max(ys) + 2) * B, max(0, (min(xs) - 1) * B):(max(xs) + 2) * B] = 255
    return Image.fromarray(m).filter(ImageFilter.GaussianBlur(6))


def wipe_sprites(ep, d):
    """差分をベースに貼り、口 × 目の 15 枚を作る。白い背景は透明にし、顔が窓に収まる正方形に切り出す"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    names = ["base", *WIPE_VARIANTS]
    key = sha("wipe-sprites", 4, [hashlib.sha256((d / f"{n}.jpg").read_bytes()).hexdigest()[:16] for n in names])
    sd = d / "sprites"; sd.mkdir(exist_ok=True)
    if fresh(sd / "sprites", key):
        return
    base = Image.open(d / "base.jpg").convert("RGB")
    var = {n: Image.open(d / f"{n}.jpg").convert("RGB").resize(base.size) for n in WIPE_VARIANTS}
    masks = {n: wipe_patch_mask(base, v) for n, v in var.items()}
    for n, m in masks.items():
        if m is None:
            print(f"注意: 差分 {n} がベースと同じ(口や目が変わっていない)。{d / (n + '.jpg')} と .key を消して wipe をやり直す")
    # 背景: 四隅から白に近い色を塗りつぶし、つながった部分を透明にする
    probe = base.copy()
    for xy in ((0, 0), (base.width - 1, 0), (0, base.height - 1), (base.width - 1, base.height - 1)):
        ImageDraw.floodfill(probe, xy, (255, 0, 255), thresh=40)
    alpha = Image.fromarray((np.asarray(probe) != [255, 0, 255]).any(2).astype(np.uint8) * 255).filter(ImageFilter.GaussianBlur(1.2))
    ys, xs = np.where(np.asarray(alpha) > 128)
    if not len(xs):
        die("ワイプのキャラクター画像から人物を切り出せない(背景が白でない)。wipe.yaml の prompt に white background を入れて作り直す")
    # 窓に入れる範囲: 人物の幅を基準に、頭の上に少し余白を取った正方形
    side = int((xs.max() - xs.min()) * 1.12)
    cx, top = (xs.min() + xs.max()) // 2, ys.min() - int(side * 0.10)
    box = (cx - side // 2, top, cx - side // 2 + side, top + side)  # 画像の外にはみ出した部分は透明になる
    sheet = Image.new("RGB", (len(MOUTHS) * 200, len(EYES) * 200), "white")
    for j, eye in enumerate(EYES):
        for i, mo in enumerate(MOUTHS):
            im = base.copy()
            if mo != "m0" and masks[mo] is not None:
                im.paste(var[mo], (0, 0), masks[mo])
            if eye != "open" and masks[eye] is not None:
                im.paste(var[eye], (0, 0), masks[eye])
            rgba = im.convert("RGBA"); rgba.putalpha(alpha)
            out = rgba.crop(box)
            out.save(sd / f"{mo}_{eye}.png")
            sheet.paste(out.convert("RGB").resize((200, 200)), (i * 200, j * 200))
    sheet.save(sd / "sheet.png")
    mark(sd / "sprites", key)
    (sd / "sprites.key").write_text(key, encoding="utf-8")


def wipe_track(ep, voice, segs, fps, narr_of):
    """ワイプの 1 フレームごとの状態 [口, 目, dx, dy, 角度, 不透明度, 名札] を作る。
    segs は [(名前, フレーム数, 喋るか, カードか, 窓の位置)]、narr_of は {区切り名: (ナレーションの名前, 声が始まる秒)}。
    ワイプはナレーションの区切りだけに出す(発表者の切り抜きの間は消す)。口の形は、ナレーションの拍ごとの母音
    (asr.py visemes が書く narr/<名前>.vis.json)と音量で決める。母音がなければ音量だけで決める"""
    import bisect
    import random

    import numpy as np
    sr = 16000
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(voice), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
    hop = sr / fps
    n = sum(s[1] for s in segs)
    rnd = random.Random(7)
    win = int(hop * 2)
    db = np.full(n, -90.0)
    for f in range(n):
        c = int((f + 0.5) * hop)
        w = x[max(0, c - win // 2):c - win // 2 + win]
        if len(w) == win:
            db[f] = 20 * math.log10(float(np.sqrt((w ** 2).mean())) + 1e-9)
    track, f0 = [], 0
    for name, nf, talk, card, _ in segs:
        mouth, env, nod = ["m0"] * nf, np.zeros(nf), np.zeros(nf)
        if talk:
            sd = db[f0:f0 + nf]
            voiced = sd[sd > -60]
            ref = float(np.percentile(voiced, 95)) if len(voiced) else -20
            nname, lead = narr_of.get(name, (None, 0.0))
            vf = ep.work / "narr" / f"{nname}.vis.json" if nname else None
            morae = json.loads(vf.read_text(encoding="utf-8"))["morae"] if vf and vf.exists() else []
            starts = [m[0] for m in morae]
            prev_lvl, prev_k = 0, -1
            for i in range(nf):
                d = sd[i] - ref
                lvl = 0 if d < -26 else 1 if d < -15 else 2 if d < -7 else 3
                lvl = max(lvl, prev_lvl - 1)  # 閉じるときは 1 段ずつ
                prev_lvl = lvl
                t = i / fps - lead
                k = bisect.bisect_right(starts, t) - 1
                m = morae[k] if 0 <= k < len(morae) and t <= morae[k][1] + 0.06 else None
                if lvl == 0 and not m:
                    mouth[i] = "m0"
                elif m:
                    # 拍の母音の形。声が小さくても拍の中なら小さく開ける。ま行・ば行・ぱ行は拍の頭で一度唇を閉じる
                    mouth[i] = "m0" if (m[3] and k != prev_k) else VOWEL_MOUTH[m[2]][max(lvl, 1) - 1]
                else:
                    mouth[i] = ("m1", "m2", "m3")[lvl - 1]
                prev_k = k if m else prev_k
                env[i] = max(0.0, min(1.0, (d + 26) / 26))
            k_ = max(1, int(fps * 0.25))  # 頭の動きは音量をなめらかにしたものに合わせる
            env = np.convolve(env, np.ones(k_) / k_, mode="same")
            # 句の終わり(声が 0.3 秒以上途切れたところ)で小さくうなずく
            quiet = 0
            for i in range(nf):
                quiet = quiet + 1 if env[i] < 0.08 else 0
                if quiet == int(fps * 0.3) and i > fps:
                    L = int(fps * 0.6)
                    for j in range(L):
                        if i - quiet + j < nf:
                            nod[i - quiet + j] = max(nod[i - quiet + j], 0.6 * math.sin(math.pi * j / L) ** 2)
        for i in range(nf):
            t = (f0 + i) / fps
            # 呼吸(ゆっくり上下)、話すときの頭の動き(音量に合わせて傾く・持ち上がる)、うなずき
            dy = 1.6 * math.sin(2 * math.pi * t / 4.3) - 4 * env[i] + 7 * nod[i]
            dx = 1.2 * math.sin(2 * math.pi * t / 6.1 + 1) * (0.5 + env[i])
            ang = 1.6 * math.sin(2 * math.pi * t / 3.1) * env[i] + 0.5 * math.sin(2 * math.pi * t / 7.3) - 1.5 * nod[i]
            track.append([mouth[i], "open", dx, dy, ang, 1.0 if talk else 0.0, card and name == "c_opening" and ep.has_intro])
        f0 += nf
    # まばたき: 2〜5 秒おきに 半目 → 閉 → 閉 → 半目。ときどき 2 回続ける
    i = int(fps * rnd.uniform(0.8, 2))
    while i < n - 4:
        for j, e in enumerate(("half", "blink", "blink", "half")):
            track[i + j][1] = e
        i += 6 if rnd.random() < 0.15 else int(fps * rnd.uniform(2.0, 5.0))
    # 不透明度: 先頭(サムネイル)には出さず 0.8 秒から。最後は締めのカードに合わせて消す。
    # 出る・消える・窓の位置が変わる境目では、0.25 秒でフェードする
    fade = int(fps * 0.25)
    base = [r[5] for r in track]
    for f in range(n):
        t = f / fps
        track[f][5] = base[f] * min(1.0, max(0.0, (t - 0.8) / 0.3)) * min(1.0, max(0.0, (n - f) / (fps * 1.2)))
    f0 = 0
    for k in range(1, len(segs)):
        f0 += segs[k - 1][1]
        if segs[k - 1][4] != segs[k][4] or segs[k - 1][2] != segs[k][2]:
            for j in range(-fade, fade):
                if 0 <= f0 + j < n:
                    track[f0 + j][5] *= abs(j + 0.5) / fade
    return track


def wipe_positions(ep):
    """ワイプの中心: (本編, {カード名 or default: (x, y)})"""
    xy = lambda v: tuple(int(x) for x in str(v).split(","))
    main, cards = xy(ep.cfg["wipe_pos"]), ep.cfg["wipe_pos_card"]
    return main, ({k: xy(v) for k, v in cards.items()} if isinstance(cards, dict) else {"default": xy(cards)})


def wipe_foot_css(ep, name, csubs):
    """カードのフッター(.foot。breeze / business などの右下の番号とシリーズ名)がワイプに隠れないよう、右の余白をワイプの左端まで広げる CSS。
    ワイプがないか、そのカードでワイプがフッターの高さまで来ないなら空。カードの字幕があるときはカードが縮んで右へずれるので、その分を換算する"""
    if not ep.cfg["wipe"]:
        return ""
    main, cards = wipe_positions(ep)
    x, y = cards.get(name, cards.get("default", main))
    r = int(ep.cfg["wipe_size"]) / 2 + 8  # 縁と影の分
    k, ox = (1690 / 1920, 115) if csubs and not ep.card_overlay else (1, 0)  # 字幕の帯: 1690x950 に縮めて x=115 に置く
    if (y + r) / k < 1080 - 140:  # フッターは下端から 140px 以内
        return ""
    return f".foot {{ right: {round(1920 - (x - r - ox) / k + 16)}px !important; }}"


def render_wipe(ep, voice, segs, out, narr_of):
    """ワイプの映像(透明つき。窓 + 影 + 名札の大きさ)を作る。(映像のパス, 窓の左上の式 x, y)を返す"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    d = wipe_dir(ep)
    D = int(ep.cfg["wipe_size"]); P = 16; C = D + 2 * P
    LH = 52  # 名札の高さ(窓の下に少し重ねる)
    H = C + LH - 12
    main, cards = wipe_positions(ep)
    def where(name, card):
        return cards.get(name[2:], cards.get("default", main)) if card else main
    segs = [(*sg, where(sg[0], sg[3])) for sg in segs]
    fps = ep.fps
    vis = [hashlib.sha256(f.read_bytes()).hexdigest()[:12] for f in sorted((ep.work / "narr").glob("*.vis.json"))]
    name = str(ep.cfg["wipe_name"] or "")
    key = sha("wipe-render", 7, wipe_key(ep), hashlib.sha256(voice.read_bytes()).hexdigest(), segs, narr_of, vis, D, fps,
              ep.cfg["wipe_bg"], ep.cfg["wipe_ring"], name, ep.has_intro)
    # 窓の位置: 本編の位置を基準に、違う位置の区切りの間だけ差を足す
    spans, t = [], 0.0
    for _, nf, _, _, w in segs:
        if w != main:
            spans.append((t, t + nf / fps, w))
        t += nf / fps
    def expr(i):
        m = main[i] - C // 2
        return f"{m}" + "".join(f"+({w[i] - main[i]})*between(t,{a:.3f},{b - 0.0001:.3f})" for a, b, w in spans)
    if fresh(out, key):
        return out, expr(0), expr(1)
    track = wipe_track(ep, voice, segs, fps, narr_of)
    S = int(D * 1.14)  # 人物は窓より少し大きく置き、揺れても縁が見えないようにする
    sp = {(m, e): Image.open(d / "sprites" / f"{m}_{e}.png").convert("RGBA").resize((S, S), Image.LANCZOS) for m in MOUTHS for e in EYES}
    circle = Image.new("L", (C, H), 0)
    ImageDraw.Draw(circle).ellipse((P, P, P + D - 1, P + D - 1), fill=255)
    shadow = Image.new("RGBA", (C, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).ellipse((P + 2, P + 6, P + D + 1, P + D + 5), fill=(0, 0, 0, 70))
    shadow = shadow.filter(ImageFilter.GaussianBlur(6))
    ring = Image.new("RGBA", (C, H), (0, 0, 0, 0))
    ImageDraw.Draw(ring).ellipse((P, P, P + D - 1, P + D - 1), outline=ep.cfg["wipe_ring"], width=max(4, D // 40))
    plate = None
    if name:  # 名札: 窓の下端に重ねる角丸の札
        cands = [FONT_CACHE / k for k in ep.fonts if "Bold" in k] + [FONT_CACHE / k for k in ep.fonts] + sorted(FONT_CACHE.glob("*Bold*.ttf"))
        ff = next((f for f in cands if f.suffix in (".ttf", ".otf") and f.exists()), None)
        font = ImageFont.truetype(str(ff), 34) if ff else ImageFont.load_default()
        plate = Image.new("RGBA", (C, H), (0, 0, 0, 0))
        dr = ImageDraw.Draw(plate)
        tw = dr.textlength(name, font=font)
        w_, top = tw + 40, C - 30
        dr.rounded_rectangle(((C - w_) / 2, top, (C + w_) / 2, top + LH - 8), radius=(LH - 8) // 2, fill="#ffffff", outline=ep.cfg["wipe_ring"])
        dr.rounded_rectangle(((C - w_) / 2 + 3, top + 3, (C + w_) / 2 - 3, top + LH - 11), radius=(LH - 14) // 2, fill="#22262b")
        dr.text((C / 2, top + (LH - 8) / 2), name, font=font, fill="#ffffff", anchor="mm")
    bg = Image.new("RGBA", (C, H), ep.cfg["wipe_bg"])
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{C}x{H}", "-r", str(fps), "-i", "-",
                             "-c:v", "qtrle", "-pix_fmt", "argb", str(out)], stdin=subprocess.PIPE)
    blank = bytes(C * H * 4)
    for m, e, dx, dy, ang, a, show_name in track:
        if a <= 0:
            proc.stdin.write(blank); continue
        ch = sp[(m, e)].rotate(ang, resample=Image.BICUBIC, center=(S / 2, S * 0.9))  # 首の付け根あたりを中心に傾ける
        win = bg.copy()
        win.alpha_composite(ch, (round(P + (D - S) / 2 + dx), round(P + (D - S) * 0.15 + dy)))
        frame = shadow.copy()
        inner = Image.new("RGBA", (C, H), (0, 0, 0, 0)); inner.paste(win, (0, 0), circle)
        frame.alpha_composite(inner); frame.alpha_composite(ring)
        if show_name and plate:
            frame.alpha_composite(plate)
        if a < 1:
            arr = np.asarray(frame).copy(); arr[..., 3] = (arr[..., 3] * a).astype(np.uint8); frame = Image.fromarray(arr)
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    if proc.wait():
        die("ワイプの映像を書き出せなかった")
    mark(out, key)
    return out, expr(0), expr(1)


# ---------- BGM ----------
def cmd_bgm(ep, a, need=420):
    ep.need_digest()
    kind = ep.cfg["bgm"]
    if kind in ("none", None, False, ""):
        return None
    bd = ep.work / "bgm"; bd.mkdir(exist_ok=True)
    src, long = bd / "bgm.wav", bd / "bgm_long.wav"
    if kind == "lyria":
        key = sha("lyria", ep.cfg["bgm_model"], ep.cfg["bgm_prompt"])
        if getattr(a, "force", False) and a.cmd == "bgm" or not fresh(src, key):
            ep.need_external("Lyria の BGM 生成")
            raw = bd / "bgm_raw"
            raw.write_bytes(gemini_audio({"model": ep.cfg["bgm_model"], "input": ep.cfg["bgm_prompt"]}, "Lyria"))  # 既定の MP3 で受け取る
            run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-ar", "48000", "-ac", "2", src]); raw.unlink(); mark(src, key)
            print(f"BGM 生成: {dur_of(src):.1f}s")
    else:
        f = ep.root / kind
        if not f.exists():
            die(f"bgm のファイルがない: {f}")
        key = sha("file", f.stat().st_size, f.stat().st_mtime)
        if not fresh(src, key):
            run(["ffmpeg", "-v", "error", "-y", "-i", f, "-ar", "48000", "-ac", "2", src]); mark(src, key)
    d = dur_of(src)
    n = max(1, math.ceil((need + 10) / max(d - 4, 1)))
    lkey = sha(Path(str(src) + ".key").read_text(encoding="utf-8"), n)
    if not fresh(long, lkey):
        if n == 1:
            shutil.copy(src, long)
        else:  # つなぎ目をクロスフェードして必要な長さまで伸ばす
            ins = sum((["-i", src] for _ in range(n)), [])
            fc, prev = [], "[0:a]"
            for i in range(1, n):
                fc.append(f"{prev}[{i}:a]acrossfade=d=4:c1=tri:c2=tri[x{i}]"); prev = f"[x{i}]"
            run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", prev, long])
        mark(long, lkey)
    return long


# ---------- 動画 ----------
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
    key = sha(params, ep.fps, src.read_bytes(), (ep.lib / "fonts.css").read_bytes(), html_files(ep, src) if custom else [])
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


def slide_name(ch, t, s=None):
    """録画がない話題のナレーション原稿の見出し名(narration.md の「## t1-1」)。章も話題も 1 から数える。
    slides(複数枚)の話題は、スライドごとに「## t1-1.1」「## t1-1.2」…"""
    return f"t{ch}-{t + 1}" + (f".{s + 1}" if s is not None else "")


DIAGRAM_KINDS = ("cycle", "hub", "layers", "matrix", "flow", "compare", "cards", "bars", "share", "stats", "timeline", "tree")  # 図解のスライド(assets/diagram.js が描く)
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


def slide_timing(ep, name, narr, first, last):
    """スライド 1 枚の (声の前の間, 声の長さ, 全体の長さ)。話題の途中のスライドは間を短くする"""
    wav = ep.work / "narr" / f"{name}.wav"
    text = narr.get(name, "")
    nd = dur_of(wav) if text and wav.exists() else max(len(text) / 6.2, 4.0)
    lead, tail = (0.4 if first else 0.25), (0.8 if last else 0.45)
    return lead, nd, lead + nd + tail


def sub_lines(text, width=28):
    """ナレーションの原稿を字幕の単位(2 行・1 行 width 字まで)に分ける"""
    def allowed(s, i):
        return s[i] not in "、。！？!?）」』】" and s[i-1] not in "（「『【"

    def priority(s, i, target):
        return s[i-1] not in "、。", abs(i - target)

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


def media_hash(ep, rel):
    f = ep.digest / str(rel)
    return hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else "missing"


def html_files(ep, src):
    files = src.parent.iterdir() if src.parent == ep.digest else src.parent.rglob("*")
    return sorted((str(f.relative_to(src.parent)), f.stat().st_size, f.stat().st_mtime)
                  for f in files if f.is_file() and f != src)


def capture_html(ep, browser, url, fd, d, clock=False, alpha=False):
    pg = new_page(browser, *(ep.size if ep.full else (1344, 756)), service_workers="block")
    blocked = []

    def local(route):
        if route.request.url.startswith("file:"):
            return route.continue_()
        blocked.append(route.request.url)
        route.abort()

    pg.context.route("**/*", local)
    pg.context.route_web_socket("**/*", lambda ws: (blocked.append(ws.url), ws.close()))
    try:
        if clock:
            pg.clock.install(time=0)
            pg.clock.pause_at(1000)
        pg.goto(url)
        capture_seq(ep, pg, fd, d, clock=clock, alpha=alpha)
    finally:
        pg.close()
        if blocked:
            die("HTML の外部通信を遮断: " + ", ".join(blocked))


def capture_seq(ep, pg, fd, d, check=False, clock=False, alpha=False):
    """開いたページの CSS アニメーション(document.getAnimations())を時刻指定で1フレームずつ fd に撮る。
    check なら、撮る前に最後の時刻へ進め、図解の崩れ(diagram.js の dgCheck)を一覧で返す"""
    pg.evaluate("""async () => {
      await document.fonts.ready;
      await Promise.all([...document.images].map((im) => im.complete ? 0 : new Promise((r) => (im.onload = im.onerror = r))));
    }""")
    if clock:
        pg.evaluate("""() => {
          window.__ready = false;
          Promise.resolve(window.PREPARE?.()).then(() => window.__ready = true);
        }""")
        for _ in range(313):
            if pg.evaluate("window.__ready"):
                break
            pg.clock.run_for(16)
        else:
            die("PREPARE が5秒以内に完了しません")
    else:
        pg.evaluate("async () => { if (window.PREPARE) await window.PREPARE(); }")
    seek = pg.evaluate("typeof window.SEEK === 'function'")
    if seek and clock:
        pg.clock.resume()
        clock = False
    end = pg.evaluate("""manual => {
      const anims = document.getAnimations();
      anims.forEach((a) => a.pause());
      window.__seek = (ms) => anims.forEach((a) => (a.currentTime = ms));
      if (manual) return window.DURATION ?? -1;
      const t = anims.map((a) => a.effect.getComputedTiming().endTime);
      return t.some((x) => !isFinite(x)) ? -1 : Math.max(0, ...t);
    }""", seek or clock)
    rec = d if end < 0 else min(d, end / 1000 + 0.2)
    issues = []
    if check:
        pg.evaluate(f"window.__seek({rec * 1000:.0f})")
        issues = pg.evaluate("window.dgCheck ? dgCheck() : []")
    n = max(1, math.ceil(rec * ep.fps))
    for i in range(n):
        ms = i * 1000 / ep.fps
        if clock and i:
            pg.clock.run_for(round(ms) - round((i - 1) * 1000 / ep.fps))
        pg.evaluate("ms => window.__seek(ms)", ms)
        if seek:
            pg.evaluate("async ms => { await window.SEEK(ms); }", ms)
            if not clock:
                pg.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
        if alpha:
            pg.screenshot(path=str(fd / f"{i:05d}.png"), type="png", omit_background=True)
        else:
            pg.screenshot(path=str(fd / f"{i:05d}.jpg"), type="jpeg", quality=95)
    return issues


def render_slide(ep, b, e, ch, t, s, sl, d, libkey, fdir, force, lead=0.4, voice=None, say=""):
    """スライドの映像の素を作る。('still', png) / ('seq', フレームのフォルダ) / ('gif', png, gif, (x, y, w, h)) と、内容のハッシュを返す。
    text / shot / image は lib/slide.html の静止画。image の gif は、静止画の #fig の位置に gif を重ねて動かす。
    html は digest/ 以下の HTML を開き、CSS アニメーション(document.getAnimations())を時刻指定で1フレームずつ撮る。
    図解(DIAGRAM_KINDS)は lib/slide.html を同じように撮る。lead(声が始まる秒)・voice(声の長さ)・say(ナレーションの原稿)で、
    原稿に要素の名前が出るころに要素を出す"""
    kind = sl.get("kind", "text")
    tag = f"{ch}_{t}" + (f"_{s}" if s is not None else "")
    color = e["chapters"][ch - 1].get("color")
    hs = "#" + f"ch={ch}&topic={t}" + (f"&s={s}" if s is not None else "")
    if kind == "html":
        src = ep.digest / sl["html"]
        key = sha("html", libkey, sl, color, src.read_bytes(), round(d, 2), ep.fps, ep.full,
                  html_files(ep, src))
        fd = fdir / f"html_{tag}"
        if force or not fresh(fd / "done", key):
            if fd.exists():
                shutil.rmtree(fd)
            fd.mkdir()
            capture_html(ep, b, src.as_uri() + hs + f"&nd={d:.2f}", fd, d, sl.get("clock", False))
            (fd / "done").touch()
            mark(fd / "done", key)
        return ("seq", fd), key
    if kind in DIAGRAM_KINDS:
        voice = max(d - lead - 0.6, 1.0) if voice is None else voice
        lib = ep.lib / "slide.html"
        key = sha("diagram", libkey, sl, color, e.get("slide_font"), e.get("slide_paper"), lib.read_bytes(),
                  round(d, 2), round(lead, 2), round(voice, 2), say, ep.fps)
        fd = fdir / f"diagram_{tag}"
        if force or not fresh(fd / "done", key):
            if fd.exists():
                shutil.rmtree(fd)
            fd.mkdir()
            pg = new_page(b, *ep.slide_size)
            pg.goto(lib.as_uri() + hs + f"&nd={d:.2f}&lead={lead:.2f}&voice={voice:.2f}&say={urllib.parse.quote(say)}")
            for x in capture_seq(ep, pg, fd, d, check=True):
                print(f"警告: 本編 {ch}-{t + 1}" + (f".{s + 1}" if s is not None else "") + f" の図解({kind}): {x}")
            pg.close()
            mark(fd / "done", key)
        return ("seq", fd), key
    png = fdir / f"slide_{tag}.png"
    img = sl.get("image")
    key = sha("slide", libkey, sl, color, e.get("slide_font"), e.get("slide_paper"), media_hash(ep, img) if img else "")
    gif = img and str(img).lower().endswith(".gif")
    if force or not fresh(png, key) or (gif and not Path(str(png) + ".rect").exists()):
        sp = new_page(b, *ep.slide_size)
        sp.goto((ep.lib / "slide.html").as_uri() + hs)
        sp.wait_for_function("window.READY === true")
        if gif:  # gif は静止画の上に重ねる。#fig の画像の位置と大きさ(object-fit: contain の実寸)を控える
            rect = sp.evaluate("""() => { const im = document.querySelector('#fig'); const r = im.getBoundingClientRect();
              const k = Math.min(r.width / im.naturalWidth, r.height / im.naturalHeight); const w = im.naturalWidth * k, h = im.naturalHeight * k;
              im.style.visibility = 'hidden'; return [r.x + (r.width - w) / 2, r.y + (r.height - h) / 2, w, h].map(Math.round); }""")
            Path(str(png) + ".rect").write_text(json.dumps(rect), encoding="utf-8")
        sp.screenshot(path=str(png)); sp.close(); mark(png, key)
    if gif:
        return ("gif", png, ep.digest / img, json.loads(Path(str(png) + ".rect").read_text(encoding="utf-8"))), key
    return ("still", png), key


def build_slide_seg(ep, ch, t, s, frame, vis, vkey, seg, narr, first, last, force, topic):
    """録画がない話題のスライド 1 枚: 映像の素を枠に入れ、ナレーションを声と字幕にする。
    話題の最初のスライドは画面全体をフェードインし、最後のスライドは画面全体をフェードアウトする。間のスライドは枠を残し、中身だけを入れ替える"""
    name = slide_name(ch, t, s)
    wav = ep.work / "narr" / f"{name}.wav"
    text = narr.get(name, "")
    has = bool(text) and wav.exists()
    lead, nd, d = slide_timing(ep, name, narr, first, last)
    key = sha("slide2", ep.sub_x, Path(str(frame) + ".key").read_text(encoding="utf-8") if frame else ("full", ep.cfg["full_subs"], ep.full_ass_head), vkey, text,
              hashlib.sha256(wav.read_bytes()).hexdigest() if has else "", ep.ass_head, ep.paper, ep.fps, first, last, round(d, 3))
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
    audio = ["-i", wav] if has else ["-f", "lavfi", "-t", f"{d:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    af = (f"[1:a]aresample=48000,loudnorm=I=-17:TP=-1.5:LRA=11,aresample=48000,asetpts=N/SR/TB,adelay={int(lead * 1000)}:all=1,apad[a]"
          if has else "[1:a]anull[a]")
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
            if ep.full:  # 静止画は 1344x756 で描いて全画面に拡大するので、gif の位置と大きさも同じ比で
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
    whole = ([f"fade=t=in:st=0:d=0.3:color={ep.paper}"] if first and "in" not in specs else []) + ([f"fade=t=out:st={d - 0.3:.3f}:d=0.3:color={ep.paper}"] if last and "out" not in specs else [])
    if ep.full:  # 枠なし: スライドが画面全体。話題の中のスライドの入れ替えも、画面全体を溶かす
        fc = (pre + layer + "".join("," + f for f in fx) + f",format=rgb24,subtitles=seg/{sn}.ass:fontsdir={FONT_CACHE},format=rgb24,"
              + "".join(f + "," for f in whole) + f"{TOYUV}[v];{af}")
        frame_in = []
    else:
        fc = (pre + layer + "".join("," + f for f in fx) + f",pad=1920:1080:44:104:color={ep.paper}[pv];"
              f"[pv][2:v]overlay=0:0:format=gbrp,format=rgb24,subtitles=seg/{sn}.ass:fontsdir={FONT_CACHE},format=rgb24,"
              + "".join(f + "," for f in whole) + f"{TOYUV}[v];{af}")
        frame_in = ["-i", frame]
    run(["ffmpeg", "-v", "error", "-y", *vin, *audio, *frame_in, *extra,
         "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{d:.3f}", *enc(ep), out], cwd=ep.work)
    mark(out, key)
    return d, True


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


def card_sub_pos(ep, name):
    # 締めカードの最下端には出典(credit)が出るので、横型ではその分だけ字幕を上げる
    if name == "outro" and ep.cfg["credit"] and not ep.portrait:
        return "960,975"
    return ep.full_pos


def icon_source(ep):
    styled = ep.digest / f"icons.{ep.cfg['style']}.js"
    return styled if styled.exists() else ep.digest / "icons.js"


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


def check_texts(ep):
    """episode.yaml / cuts.yaml / narration.md の誤りを集める。(エラー一覧, 警告一覧) を返す。
    ビルドで止まる誤り(YAML が読めない、章番号の不一致)と、できあがりがおかしくなる誤り(字幕が区間の外、原稿の見出し漏れ)を、ビルド前に出す"""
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
    cards, _ = ep.narration()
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
    for w in want:
        if w not in cards:
            warns.append(f"narration.md: 「## {w}」がない(このカードは無音になる)")
    for c in cards:
        if c not in want:
            warns.append(f"narration.md: 「## {c}」に対応するカードがない(読まれない)")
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
    talk = sum(float(r.split()[2].rstrip("s*")) for r in rows if re.fullmatch(r"t\d+(_\d+)?", r.split()[1]))
    print(f"見積もり: 全体 {ts(total)}(本編 {ts(talk)}、カード {ts(total - talk)})。* は音声未生成のため文字数からの推定(±15%)")
    if warns:
        print(f"注意 {len(warns)} 件(上に表示)。誤りはなし。video を実行できる")
    else:
        print("誤り・注意なし。video を実行できる")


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
    libkey = sha(libkey, sorted((c, char_key(ep, c)) for c in {x.get("char") for x in e.get("chapters", [])} if c))
    cuts = ep.cuts()
    chapters = e.get("chapters") or []
    if not chapters:
        die("episode.yaml に chapters がない")
    narr = cmd_narration(ep, argparse.Namespace(only=None, force=False), quiet=True)
    seg = ep.work / "seg"; seg.mkdir(exist_ok=True)
    fdir = ep.work / "frames"; fdir.mkdir(exist_ok=True)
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
        plan.append(("ending", f"id=ending&img={urllib.parse.quote(img.as_uri(), safe=':/')}", 1.5, ep_slice(e, "ending")))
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
                pg_.goto((ep.lib / "frame.html").as_uri() + f"#ch={ch}&topic={t}"); pg_.reload()
                pg_.wait_for_function("window.READY === true")
                pg_.screenshot(path=str(frame), omit_background=True); mark(frame, fkey)
            if sls:
                page()
                for k, (s_, sl) in enumerate(sls):
                    first, last = k == 0, k == len(sls) - 1
                    lead0, nd0, d0 = slide_timing(ep, slide_name(ch, t, s_), narr, first, last)
                    vis, vkey = render_slide(ep, b, e, ch, t, s_, sl, d0, libkey, fdir, a.force, lead0, nd0, narr.get(slide_name(ch, t, s_), ""))
                    d, did = build_slide_seg(ep, ch, t, s_, frame, vis, vkey, seg, narr, first, last, a.force, cuts[ch][t])
                    sn = slide_seg_name(ch, t, s_)
                    if did:
                        made.append(sn); print(f"本編 {ch}-{t + 1}" + (f".{s_ + 1}" if s_ is not None else "") + f"「{cuts[ch][t]['title']}」 {sl.get('kind', 'text')} {d:.1f}s")
                    order.append(sn); talk[sn] = (bool(narr.get(slide_name(ch, t, s_))), False, slide_name(ch, t, s_), lead0)
                continue
            if any(cuts[ch][t].get(k) for k in ("telop", "lower_third", "overlays")):
                page()
            d, did = build_topic(ep, e, ch, t, cuts[ch][t], frame, seg, a.force, b)
            if did:
                made.append(f"t{ch}{t}"); print(f"本編 {ch}-{t + 1}「{cuts[ch][t]['title']}」 {d:.1f}s")
            order.append(f"t{ch}{t}"); talk[f"t{ch}{t}"] = (False, False, None, 0.0)
            continue
        name, h, tail, used = item
        wav = ep.work / "narr" / f"{name}.wav"
        has_narr = name in narr and wav.exists()
        nd = dur_of(wav) if has_narr else 5.0
        out = seg / f"c_{name}.mkv"
        csubs = bool(ep.cfg["card_subs"]) and has_narr
        lines = sub_lines(narr[name], ep.line_width) if csubs else []
        foot_css = wipe_foot_css(ep, name, csubs)
        key = sha("card", libkey, used, h, tail, ep.fps, name == last_card, ep.full, ep.card_overlay, hashlib.sha256(wav.read_bytes()).hexdigest() if has_narr else nd,
                  img.stat().st_mtime if name == "ending" else 0, ep.paper, "thumb2" if name == "opening" else "",
                  (ep.card_ass_head, narr.get(name), lines, card_sub_pos(ep, name)) if csubs else "", foot_css)
        if a.force or not fresh(out, key):
            pg_ = page()
            pg_.goto((ep.lib / "cards.html").as_uri() + "#" + h + f"&nd={nd:.2f}"); pg_.reload()
            pg_.wait_for_function("window.READY === true")
            if foot_css:
                pg_.add_style_tag(content=foot_css)
            d = max(pg_.evaluate("window.END") / 1000 + 1.0, 0.5 + nd + tail)
            nf = math.ceil(d * ep.fps)
            fd = seg / f"c_{name}"; fd.mkdir(exist_ok=True)
            for f in fd.glob("*.jpg"):
                f.unlink()
            for i in range(nf):
                pg_.evaluate(f"seek({i * 1000 / ep.fps})")
                pg_.screenshot(path=str(fd / f"{i:05d}.jpg"), type="jpeg", quality=95)
            d = nf / ep.fps
            fo = 1.2 if name == last_card else 0.3  # 最後のカードはゆっくり消す
            audio = ["-i", wav] if has_narr else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            af = "[1:a]aresample=48000,loudnorm=I=-17:TP=-1.5:LRA=11,aresample=48000,asetpts=N/SR/TB,adelay=500:all=1,apad[a]" if has_narr else "[1:a]anull[a]"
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
                    style_, pos = ("Full", card_sub_pos(ep, name)) if ep.card_overlay else ("Narr", "960,1015")
                    ass += f"Dialogue: 0,{ass_ts(at)},{ass_ts(min(at + span, d - 0.05))},{style_},,0,0,0,,{{\\pos({pos})}}{x}\n"
                    at += span
                (seg / f"c_{name}.ass").write_text(ass, encoding="utf-8")
                shrink = "" if ep.card_overlay else f",scale=1690:950:flags=lanczos,pad=1920:1080:115:0:color={ep.paper}"
                sub = f"{shrink},subtitles=seg/c_{name}.ass:fontsdir={FONT_CACHE},format=rgb24"
            base = f"[0:v]scale=in_color_matrix=bt601:in_range=pc:out_range=pc,format=rgb24{sub},fade=t=out:st={d - fo:.3f}:d={fo}:color={ep.paper}"
            thumb_in = []
            if name == "opening":
                # サムネイル: 停止中のプレーヤーは先頭フレームを表示するので、それを先頭に置き、0.5 秒かけてオープニングの頭に溶かす。
                # スタイルの cards.html に id="thumb"(タイトルスライド)があればそれを、なければオープニングの完成状態を使う
                if 'id="thumb"' in (ep.lib / "cards.html").read_text(encoding="utf-8"):
                    pg_.goto((ep.lib / "cards.html").as_uri() + "#id=thumb"); pg_.reload()
                    pg_.wait_for_function("window.READY === true")
                pg_.evaluate("seek(window.END)")
                pg_.screenshot(path=str(ep.work / "thumb.png"))
                thumb_in = ["-loop", "1", "-framerate", ep.fps, "-t", "0.6", "-i", ep.work / "thumb.png"]
                vf = f"{base}[b];[2:v]format=rgba,fade=t=out:st={1 / ep.fps:.4f}:d=0.5:alpha=1[th];[b][th]overlay=eof_action=pass:format=gbrp,format=rgb24,{TOYUV}[v]"
            else:
                vf = f"{base},fade=t=in:st=0:d=0.3:color={ep.paper},{TOYUV}[v]"
            run(["ffmpeg", "-v", "error", "-y", "-framerate", ep.fps, "-i", fd / "%05d.jpg", *audio, *thumb_in, "-filter_complex",
                 f"{vf};{af}", "-map", "[v]", "-map", "[a]", "-t", f"{d:.3f}", *enc(ep), out], cwd=ep.work)
            shutil.rmtree(fd)
            mark(out, key); made.append(f"c_{name}"); print(f"カード {name} {d:.1f}s")
        order.append(f"c_{name}"); talk[f"c_{name}"] = (has_narr, True, name, 0.5)
    if b:
        b.close(); p.stop()

    # 結合
    (seg / "list.txt").write_text("".join(f"file '{n}.mkv'\n" for n in order), encoding="utf-8")
    total, lines = 0.0, []
    for n in order:
        d = dur_of(seg / f"{n}.mkv"); lines.append(f"  {ts(total):>8}  {n} ({d:.1f}s)"); total += d
    bgm = None if a.no_bgm else cmd_bgm(ep, a, need=total)
    # 音声は、区切りごとに「時刻を捨ててサンプルの並びどおりに読み、映像の長さちょうどに切りそろえて」から
    # 1 本の WAV につなぐ。loudnorm は先読みのために冒頭約 3 秒のパケット時刻を乱し(0.019 秒間隔で詰め込み、
    # その後 2.3 秒飛ぶ)、サンプルも映像より数十 ms 短くなる。サンプルの並びは正しいので手元のプレーヤーは
    # 平気だが、時刻を信じる側(Google ドライブ等の再エンコード、aresample=async)は声を捨てて無音を埋める
    # (2026-10 に発生)。時刻を「そろえる」のではなく「付け直す」こと。
    fps = float(ep.fps)
    ins, fc, total, segs, cues = [], [], 0.0, [], []
    for i, n in enumerate(order):
        fr = int(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(seg / f"{n}.mkv")]).split()[0].strip(b","))
        cues += caption_cues(seg / f"{n}.ass", total)  # 区切りの開始時刻はフレーム数から出す(完成動画の時刻と合わせるため)
        ns = round(fr * 48000 / fps); total += fr / fps; segs.append((n, fr, *talk[n][:2]))
        ins += ["-i", seg / f"{n}.mkv"]
        fc.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,asettb=1/48000,asetpts=N,apad=whole_len={ns},atrim=end_sample={ns},asetpts=N[a{i}]")
    fc.append("".join(f"[a{i}]" for i in range(len(order))) + f"concat=n={len(order)}:v=0:a=1[a]")
    voice = ep.work / "voice.wav"
    run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[a]", "-c:a", "pcm_s16le", voice])
    END = "asettb=1/48000,asetpts=N"
    mix, graph = ["-i", voice], [f"[1:a]{END}[a]"]
    if bgm:
        # BGM は小さめに敷き、声(ナレーション・発表者)が入っている間はほぼ聞こえないところまで下げる(サイドチェーン。
        # 実測で約 -21dB)。倍速で再生すると、プレーヤーの時間伸縮で音楽が崩れて声が聞き取りにくくなるため。
        # 声が 1.5 秒ほど途切れると元の音量に戻る。release が短いと語間で BGM が出入りし、倍速ではそれが目立つ。
        # 子音の帯域(2〜4kHz)と高域のアタックも削り、崩れた音が声にかぶらないようにする
        mix += ["-i", bgm]
        graph = [f"[2:a]aresample=48000,{BGM_EQ},volume={ep.cfg['bgm_gain']},afade=t=in:st=0:d=1.0,afade=t=out:st={total - 3.0:.2f}:d=3.0[b];[1:a]asplit[m][k];"
                 f"[b][k]sidechaincompress=threshold=0.02:ratio=12:attack=10:release=1200[bd];[m][bd]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.84:level=false,{END}[a]"]
    vmap = "0:v"
    if ep.cfg["wipe"]:
        if not wipe_key(ep):
            die(f"ワイプの画像がまだない。先に digest.py wipe {ep.root} を実行する(設定 wipe: {ep.cfg['wipe']})")
        # 口の形に使う、ナレーションの拍ごとの母音(asr.py visemes。音声が同じなら作り直さない)
        r = subprocess.run(["uv", "run", str(SKILL / "scripts" / "asr.py"), "visemes", str(ep.root)], check=False, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else "注意: ナレーションの母音を取れなかった。口は音量だけで動かす\n" + r.stderr[-800:])
        wv, wx, wy = render_wipe(ep, voice, segs, ep.work / "wipe.mov", {n: talk[n][2:] for n in order})
        wi = len(mix) // 2 + 1
        mix += ["-i", wv]
        graph.append(f"[0:v]scale={RGB_IN}[bv];[{wi}:v]format=rgba[wp];[bv][wp]overlay=x='{wx}':y='{wy}':eval=frame:format=gbrp:eof_action=pass,{TOYUV}[v]")
        vmap = "[v]"
    mix += ["-filter_complex", ";".join(graph), "-map", vmap, "-map", "[a]"]
    tmp = ep.work / "digest.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", seg / "list.txt", *mix, "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", *TAG,
         "-r", ep.fps, "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-t", f"{total:.3f}", "-movflags", "+faststart", tmp])
    # 検査: 音声パケットの時刻が連続か(末尾の 1 個以外はすべて 1024 サンプル間隔のはず)
    pk = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "packet=pts", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.split()
    pts = [int(x.strip(",")) for x in pk if x.strip(",").lstrip("-").isdigit()]
    bad = sum(1 for x, y in zip(pts, pts[1:]) if y - x != 1024)
    if bad:
        sys.exit(f"音声パケットの時刻が不連続です({bad} か所)。このまま配ると Google ドライブ等のプレビューで音が崩れます: {tmp}")
    # 検査: 区切りを順に並べた音(時刻を無視)と、完成動画の音の長さが合うか。声が捨てられていれば合わない
    def nsamp(args):
        r = subprocess.run(["ffmpeg", "-v", "error", *args, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
        return len(r) // 2 / 8000
    got = nsamp(["-i", str(tmp)])
    if abs(total - got) > 0.1:
        sys.exit(f"完成動画の音の長さ({got:.2f}s)が映像の長さ({total:.2f}s)と合いません。結合で音が欠けたかずれています: {tmp}")
    # 検査: 時刻どおりに組み直しても音量の並びが変わらないか(時刻を信じる配布先での聞こえ方の模擬)
    def prof(extra):
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp), "-vn", *extra, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
        import array
        x = array.array("h", r[: len(r) // 2 * 2]); h = 2000
        return [sum(abs(v) for v in x[k:k + h]) / h for k in range(0, len(x) - h + 1, h)]
    p0, p1 = prof([]), prof(["-af", "aresample=async=1:first_pts=0"])
    lost = sum(1 for u, v in zip(p0, p1) if u > 300 and v < u * 0.3)
    if lost or abs(len(p0) - len(p1)) > 4:
        sys.exit(f"時刻どおりに再生すると音が欠けます({lost * 0.25:.1f} 秒分)。Google ドライブ等のプレビューで声が消えます: {tmp}")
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
    lu = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(ep.movie), "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    m = re.search(r"I:\s+(-?[\d.]+) LUFS[\s\S]*?Peak:\s+(-?[\d.]+) dBFS", lu[lu.rfind("Summary"):])
    print(f"出力: {ep.movie}({ts(total)}、BGM {'あり' if bgm else 'なし'}" + (f"、{m.group(1)} LUFS、ピーク {m.group(2)} dBFS" if m else "") + ")")
    if ep.thumb.exists():
        print(f"サムネイル: {ep.thumb}(動画の先頭フレームと同じ)")
    if not (e.get("ending") and img.exists()) and e.get("ending"):
        print("注意: グラレコ画像がまだないので、エンディング(グラレコ全景)のカードは入れていない。image の後に video を再実行する")


def cmd_status(ep, a):
    print("設定:")
    for k in ("genre", "style", "layout", "topic_title", "size", "external_api", "minutes_format", "narration", "voice", "bgm", "bgm_gain", "clean_audio", "credit", "output_dir", "file_names"):
        print(f"  {k}: {ep.cfg[k]!r}")
    print(f"  スタイルのフォルダ: {ep.style_dir}")
    print(f"  プロジェクト共通(設定・ルール・用語集): {ep.digesta}" + (f"(用語集 {len(glossary(ep.digesta))} 語)" if ep.digesta.exists() else "(なし)"))
    if ep.digesta_local.exists():
        print(f"  この会議(優先): {ep.digesta_local}(用語集 {len(glossary(ep.digesta_local))} 語)")
    if (ep.digest / "rules.md").exists():
        print(f"  注意: {ep.digest / 'rules.md'} は以前の置き場所。中身を {ep.digesta_local} に移して消す")
    if (ep.root.parent / "digest-rules.md").exists():
        print(f"  注意: {ep.root.parent / 'digest-rules.md'} は以前の置き場所。中身を digesta.md に移して消す")
    print(f"  Gemini API キー: {gemini_key_source()[1] or 'なし'}")
    if (ep.digest / "chars.yaml").exists():
        have = sorted(p.stem for p in (ep.digest / "chars").glob("*.jpg")) if (ep.digest / "chars").exists() else []
        print(f"  キャラクター画像: {', '.join(have) or 'なし'}(定義 {len(chars_spec(ep))} 体)")
    rec = ep.media(VIDEO_EXT + AUDIO_EXT, required=False)
    if rec is None:
        print("  × 録画: (なし。動画は cuts.yaml の slide で作る)")
    for label, f in [*([("録画", rec)] if rec else []), ("digesta.md", ep.digesta_local), ("minutes.md", ep.digest / "minutes.md"), ("グラレコ HTML", ep.grareco_src),
                     ("episode.yaml", ep.digest / "episode.yaml"), ("cuts.yaml", ep.digest / "cuts.yaml"), ("narration.md", ep.digest / "narration.md"),
                     ("議事録", ep.doc("minutes", "md") if ep.doc("minutes", "md").exists() else ep.doc("minutes", "docx")), ("画像 4K", ep.image("4k")), ("動画", ep.movie), ("サムネイル", ep.thumb)]:
        print(f"  {'○' if f.exists() else '×'} {label}: {f.relative_to(ep.root) if f.exists() else '(なし)'}")
    for src, out, what in [(ep.digest / "minutes.md", ep.doc("minutes", "md"), "議事録"), (ep.grareco_src, ep.image("4k"), "画像"), (ep.digest / "narration.md", ep.movie, "動画"), (ep.digest / "cuts.yaml", ep.movie, "動画"), (ep.digest / "episode.yaml", ep.movie, "動画")]:
        if src.exists() and out.exists() and src.stat().st_mtime > out.stat().st_mtime:
            print(f"  ※ {src.name} が{what}より新しい → 作り直しが必要")


def main():
    for f in (sys.stdout, sys.stderr):  # Windows のパイプ出力は既定が cp932 で、日本語の一部の文字で落ちる。UTF-8 にそろえる
        f.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["init", "minutes", "sheet", "grid", "crop", "frames", "plan", "image", "narration", "bgm", "video", "voices", "chars", "wipe", "status", "shot", "figures"])
    ap.add_argument("dir")
    ap.add_argument("args", nargs="*")
    ap.add_argument("--force", action="store_true", help="キャッシュを無視して作り直す")
    ap.add_argument("--only", help="narration / chars: 作り直す名前(カンマ区切り)")
    ap.add_argument("--no-bgm", action="store_true", help="video: BGM を入れない")
    ap.add_argument("--split", action="store_true", help="image: 章ごとのパネルも 16:9 の画像に切り出す")
    ap.add_argument("--step", type=int, default=150, help="sheet: フレーム間隔(秒)")
    ap.add_argument("--all", action="store_true", help="frames: 本編カットの最後のフレームも抜く")
    ap.add_argument("--format", choices=["md", "docx", "both"], help="minutes: 出力形式(省略時は設定の minutes_format)")
    a = ap.parse_args()
    ep = Ep(a.dir)
    ENV_DIRS[:] = [ep.root, ep.root.parent, Path.cwd()]
    {"init": cmd_init, "minutes": cmd_minutes, "sheet": cmd_sheet, "grid": cmd_grid, "crop": cmd_crop, "frames": cmd_frames, "plan": cmd_plan, "image": cmd_image, "narration": cmd_narration, "bgm": cmd_bgm,
     "video": cmd_video, "voices": cmd_voices, "chars": cmd_chars, "wipe": cmd_wipe, "status": cmd_status, "shot": cmd_shot, "figures": cmd_figures}[a.cmd](ep, a)


if __name__ == "__main__":
    main()
