"""設定・会議(Ep)・共通の小道具"""

import functools
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import ClassVar, NoReturn

import yaml

SKILL = Path(__file__).resolve().parent.parent.parent  # scripts/digestlib/ から skill のフォルダへ
FONT_CACHE = Path.home() / ".cache/digesta/fonts"
# 手元だけの拡張。このファイルがあれば読み込む(local_narrator を参照)
LOCAL = Path.home() / ".config/digesta/local.py"
FFMPEG_BIN = Path.home() / ".cache/digesta/bin"  # 同梱の ffmpeg へのリンクの置き場所
VIDEO_EXT, AUDIO_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".webm"), (".m4a", ".mp3", ".wav", ".aac")
STYLES = SKILL / "assets/styles"
GENRES = {
    "meeting": {},
    "ceremony": {"style": "business"},
    "conference": {
        "style": "breeze",
        "bgm_prompt": "Light modern instrumental with a steady pulse, unobtrusive under conference talks.",
    },
    "council": {
        "style": "business",
        "bgm_prompt": "Minimal quiet neutral instrumental, no dramatic changes or vocals.",
        "voice_style": "Read the proceedings in Japanese in a calm, neutral, factual tone.",
    },
    "wedding": {
        "bgm_prompt": "Bright celebratory acoustic instrumental, warm piano and gentle strings, no vocals.",
        "voice_style": "Warm and sincere Japanese narration, gentle pace with natural pauses.",
    },
    "event": {
        "bgm_prompt": "Energetic instrumental groove, crisp drums and bright hooks, no vocals."
    },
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
    "narration_speed": 1.0,  # ナレーションを読む速さ(倍率、0.5〜2.0)。声の高さは変えない。録画の切り抜きの声には効かない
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
    # カードを減らして録画を早く見せる(wide / frame)。章カードの代わりに、章の最初の切り抜きへ章名の帯を重ねる(frame は枠に章が出るので帯なし)。
    # 章ごとのまとめカードも出さず、episode.yaml の summary(全体のまとめ)を 1 枚だけ出す
    "compact": False,
    # 録画の切り抜きの字幕を、話した所まで色を変える。光るのは、語の時刻(asr.py windows --asr)があり、文が発話とほぼ同じ字幕だけ
    "karaoke": False,
    # 話している人に画面を寄せるとき(cuts.yaml の follow)の、それぞれが映る領域。{名前: 幅:高さ:左:上}(録画のピクセル)
    "speakers": {},
    "topic_title": "top-left",  # layout: wide で冒頭 3 秒だけ出す話題名の位置: top-left / top-right / none。録画の左上にロゴがあるなら top-right
    "size": "1920x1080",  # layout: full のみ 1080x1920 も選べる
    "full_cards": "opening,outro",  # layout: full で出すカード。opening / chapter / recap / ending / outro をカンマ区切りか YAML のリストで
    "full_subs": True,  # layout: full で、スライドのナレーションを画面の下に字幕で出す(白い文字に黒い縁)
}
# 合成は RGB で行い、最後に一度だけ bt709 リミテッドレンジへ変換する(カードと本編で色を揃えるため)
RGB_IN = "in_color_matrix=bt709:in_range=tv:out_range=pc,format=gbrp"
TOYUV = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
TAG = [
    "-colorspace",
    "bt709",
    "-color_primaries",
    "bt709",
    "-color_trc",
    "bt709",
    "-color_range",
    "tv",
]
BGM_EQ = (
    "highpass=f=120,lowpass=f=4500,equalizer=f=2500:t=q:w=1.2:g=-6"  # BGM から声の帯域と高域を引く
)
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

CPS = 6.2  # 日本語の読み上げは、等倍で 1 秒 6 文字強。音声がまだないときの尺の見積もりに使う
CHAPTER_COLORS = ("coral", "magenta", "orange", "teal", "blue", "purple", "green")  # 章に使える色


def die(msg) -> NoReturn:
    sys.exit("エラー: " + msg)


@functools.cache
def _local(path):
    spec = importlib.util.spec_from_file_location("digesta_local", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def local_narrator(cfg, voice=None):
    """手元の拡張(~/.config/digesta/local.py)がこの設定のナレーションを引き受けるなら (名前, 読む関数) を、
    引き受けないなら None を返す。拡張には narrator(cfg, voice) を書き、同じ形で返す。
    読む関数は (text, dst) を受けて dst に WAV を書く。名前は、声を作り直すかの判定と表示に使う"""
    if not LOCAL.is_file():
        return None
    narrator = getattr(_local(LOCAL), "narrator", None)
    return narrator(cfg, voice) if narrator else None


def report(errs, warns, then):
    """検査の注意と誤りを表示し、誤りがあれば止める。then は「直してから」に続ける文言"""
    for w in warns:
        print("注意:", w)
    for x in errs:
        print("誤り:", x)
    if errs:
        die(f"{len(errs)} 件の誤りを直してから {then}")


def run(cmd, cwd=None, check=True):
    """コマンドを実行して結果を返す。check=False なら、失敗しても止めずに結果を返す"""
    r = subprocess.run(
        [str(c) for c in cmd],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        cwd=cwd,
    )
    if check and r.returncode:
        die("コマンド失敗: " + " ".join(str(c) for c in cmd[:6]) + " …\n" + r.stderr[-3000:])
    return r


def ensure_libass():
    """字幕を焼き込むフィルタ(subtitles。libass)のある ffmpeg を、この後の処理が使うようにする。
    Homebrew の ffmpeg にはないので、その場合は imageio-ffmpeg に同梱のものを PATH の先頭に置く"""
    exe = shutil.which("ffmpeg")
    if exe and " subtitles " in run([exe, "-hide_banner", "-filters"]).stdout:
        return
    from imageio_ffmpeg import get_ffmpeg_exe

    link = FFMPEG_BIN / "ffmpeg"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.unlink(missing_ok=True)
    link.symlink_to(get_ffmpeg_exe())
    os.environ["PATH"] = str(FFMPEG_BIN) + os.pathsep + os.environ.get("PATH", "")


def grab_frame(src, t, out, vf=None):
    """src の t 秒のフレームを 1 枚、out に書き出す。vf を渡すと、そのフィルタを掛ける"""
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            t,
            "-i",
            src,
            "-frames:v",
            "1",
            *(["-vf", vf] if vf else []),
            "-y",
            out,
        ]
    )


def dur_of(p):
    return float(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]
        )
    )


def frame_size(video):
    """録画の (幅, 高さ)"""
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries"]
    out = subprocess.check_output([*cmd, "stream=width,height", "-of", "csv=p=0", str(video)])
    w, h = out.decode().split()[0].strip(",").split(",")[:2]
    return int(w), int(h)


def crop_fits(crop, size):
    """crop が 幅:高さ:左:上 の形で、大きさ size の録画に収まるか"""
    m = re.fullmatch(r"(\d+):(\d+):(\d+):(\d+)", str(crop))
    w, h, left, upper = map(int, m.groups()) if m else (0, 0, 0, 0)
    return bool(w and h) and left + w <= size[0] and upper + h <= size[1]


def ts(t):
    return f"{int(t // 60)}:{t % 60:05.2f}"


def ass_ts(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def ass_sec(s):
    h, m, sec = s.split(":")
    return int(h) * 3600 + int(m) * 60 + float(sec)


def portrait_head(head):
    """横型の ASS のヘッダーを、縦型 1080x1920 の座標にする"""
    return head.replace("PlayResX: 1920", "PlayResX: 1080").replace(
        "PlayResY: 1080", "PlayResY: 1920"
    )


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
        text = (
            re.sub(r"\{[^}]*\}", "", f[9])
            .replace("\\N", "\n")
            .replace("\\n", "\n")
            .replace("\\h", " ")
            .strip()
        )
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

    srt = "".join(
        f"{i}\n{stamp(s, ',')} --> {stamp(e, ',')}\n{t}\n\n" for i, (s, e, t) in enumerate(cues, 1)
    )
    vtt = "WEBVTT\n\n" + "".join(
        f"{stamp(s, '.')} --> {stamp(e, '.')}\n{t}\n\n" for s, e, t in cues
    )
    movie.with_suffix(".srt").write_text(srt, encoding="utf-8")
    movie.with_suffix(".vtt").write_text(vtt, encoding="utf-8")


def sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(
            p
            if isinstance(p, bytes)
            else json.dumps(p, ensure_ascii=False, sort_keys=True, default=str).encode()
        )
        h.update(b"\0")
    return h.hexdigest()[:20]


def fresh(path, key):
    """path が key と同じ入力から作られていれば True(作り直し不要)"""
    k = Path(str(path) + ".key")
    return Path(path).exists() and k.exists() and k.read_text(encoding="utf-8") == key


def mark(path, key):
    """path を key の入力から作ったと記録する。path がなければ、目印として空のファイルを作る"""
    if not Path(path).exists():
        Path(path).touch()
    Path(str(path) + ".key").write_text(key, encoding="utf-8")


def style_dirs(setting, base):
    """スタイルを探すフォルダの一覧。設定 styles_path、環境変数 DIGESTA_STYLES_PATH、同梱の assets/styles の順"""
    items = [*setting] if isinstance(setting, list) else str(setting or "").split(os.pathsep)
    items += os.environ.get("DIGESTA_STYLES_PATH", "").split(os.pathsep)
    dirs = [(base / Path(i).expanduser()).resolve() for i in map(str.strip, map(str, items)) if i]
    return list(dict.fromkeys(dirs + [STYLES]))


def frontmatter(path):
    """Markdown 冒頭の --- で挟んだ YAML を dict で返す"""
    if not path.exists():
        return {}
    s = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", s, re.DOTALL)
    return (yaml.safe_load(m.group(1)) or {}) if m else {}


def glossary_terms(ep):
    """プロジェクトと会議フォルダの用語集を合わせて {表記: 語} で返す。同じ語は会議フォルダのものが丸ごと勝つ
    (読みを書かずに語だけ書けば、その会議ではプロジェクトの読み替えを止められる)"""
    return {
        **{r["表記"]: r for r in glossary(ep.digesta)},
        **{r["表記"]: r for r in glossary(ep.digesta_local)},
    }


def glossary(path):
    """digesta.md の「## 用語集」節を [{表記, 読み, 聞き違い, メモ}] で返す。
    行頭の「- 」が語。その子の箇条の「読み:」「聞き違い:」が値、それ以外の子の箇条がメモ"""
    if not path.exists():
        return []
    rows, on = [], False
    for line in re.sub(
        r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.DOTALL
    ).splitlines():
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
        settings = {
            **frontmatter(self.root.parent / "digest-rules.md"),
            **frontmatter(self.digesta),
            **frontmatter(self.digest / "rules.md"),
            **frontmatter(self.digesta_local),
        }
        genre = settings.get("genre", DEFAULTS["genre"])
        if not isinstance(genre, str) or genre not in GENRES:
            die(f"genre は {' / '.join(GENRES)} のどれか(いまは {genre!r})")
        self.cfg = {**DEFAULTS, **GENRES[genre], **settings}
        unknown = set(self.cfg) - set(DEFAULTS) - {"video"}
        if unknown:
            print("注意: 知らない設定キー(無視する):", ", ".join(sorted(unknown)))
        if (
            self.cfg["external_api"] == "deny"
        ):  # 外部送信しない設定なら、ローカルで済む方法に切り替える
            if self.cfg["narration"] == "gemini" and not local_narrator(self.cfg):
                self.cfg["narration"] = "say"
            if self.cfg["bgm"] == "lyria":
                self.cfg["bgm"] = "none"
        self.out = self.root / self.cfg["output_dir"]
        if self.cfg["file_names"] not in self.FILE_NAMES:
            die(
                f"file_names は {' / '.join(self.FILE_NAMES)} のどれか(いまは {self.cfg['file_names']!r})"
            )
        self.fps = int(self.cfg["fps"])
        sp = self.cfg["narration_speed"]
        if isinstance(sp, bool) or not isinstance(sp, (int, float)) or not 0.5 <= sp <= 2:
            die(f"narration_speed は 0.5〜2.0 の数(いまは {sp!r})")
        self.speed = float(sp)
        self.cps = CPS * self.speed  # この会議のナレーションが 1 秒に読む文字数
        self.style_dirs = style_dirs(self.cfg["styles_path"], self.root.parent)
        self.style_dir = next(
            (
                d / str(self.cfg["style"])
                for d in self.style_dirs
                if (d / str(self.cfg["style"]) / "style.yaml").exists()
            ),
            None,
        )
        if not self.style_dir:
            names = sorted(
                {
                    p.name
                    for d in self.style_dirs
                    if d.is_dir()
                    for p in d.iterdir()
                    if (p / "style.yaml").exists()
                }
            )
            die(
                f"スタイル '{self.cfg['style']}' がない。使えるのは: "
                + ", ".join(names)
                + "\n探したフォルダ: "
                + ", ".join(map(str, self.style_dirs))
            )
        self.style = (
            yaml.safe_load((self.style_dir / "style.yaml").read_text(encoding="utf-8")) or {}
        )
        self.fonts = {k: tuple(v) for k, v in (self.style.get("fonts") or {}).items()}
        # 引用符なしの 0xf0f0f0 は YAML が整数(15790320)として読む。そのまま文字列にして ffmpeg に渡すと
        # 先頭6桁「157903」の濃い緑になり、カードの出入りが緑を経由していた。16進に戻して渡す
        paper = self.style.get("paper", "0xffffff")
        self.paper = f"0x{paper:06x}" if isinstance(paper, int) else str(paper)
        if not self.cfg["bgm_prompt"]:
            self.cfg["bgm_prompt"] = GENRES[genre].get("bgm_prompt") or self.style.get(
                "bgm_prompt", ""
            )
        self.ass_head = ASS_HEAD.format(font=self.style.get("subtitle_font", "sans-serif"))
        # 録画がない話題(スライド)の字幕の中心の x。ワイプはナレーションの間だけ出て字幕の枠の右端に重なるので、左へ寄せる(2 行・28 字でも届かない位置)。
        # 発表者の切り抜きの間はワイプを出さないので、切り抜きの字幕は中央のまま
        self.sub_x = int(self.cfg["wipe_sub_x"]) if self.cfg["wipe"] else 960
        # カードのナレーションの字幕(下の帯に出す)
        self.card_ass_head = self.ass_head.replace(
            "\n\n[Events]",
            "\nStyle: Narr,{font},46,&H0022262B,&H0022262B,&H00FFFFFF,&H00000000,0,0,0,0,100,100,1,0,1,0,0,5,60,60,0,1\n\n[Events]".replace(
                "{font}", self.style.get("subtitle_font", "sans-serif")
            ),
        )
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
        self.compact = self.cfg["compact"]
        if not isinstance(self.compact, bool):
            die(f"設定 compact は true / false(いまは {self.compact!r})")
        if self.compact and self.full:
            die("compact は layout: wide / frame で使う(full で出すカードは full_cards で選ぶ)")
        self.karaoke = self.cfg["karaoke"]
        if not isinstance(self.karaoke, bool):
            die(f"設定 karaoke は true / false(いまは {self.karaoke!r})")
        if self.cfg["topic_title"] not in TOPIC_TITLE_POS:
            die(
                f"設定 topic_title は {' / '.join(TOPIC_TITLE_POS)}(いまは {self.cfg['topic_title']!r})"
            )
        self.clip_size = (1920, 1080) if self.wide else (1344, 756)
        # カードの字幕を、カードを縮めずに重ねるか(全画面では常に重ねる)
        self.card_overlay = self.full or bool(self.cfg["card_subs_overlay"])
        fc = self.cfg["full_cards"]
        self.full_cards = {
            x.strip() for x in (fc if isinstance(fc, list) else str(fc).split(",")) if x.strip()
        }
        # 全画面の字幕: 白い文字に黒い縁と薄い影(背景の色を選ばない)
        self.full_ass_head = self.ass_head.replace(
            "\n\n[Events]",
            "\nStyle: Full,{font},54,&H00FFFFFF,&H00FFFFFF,&H00141414,&H64000000,0,0,0,0,100,100,1,0,1,4,2,5,60,60,0,1\n\n[Events]".replace(
                "{font}", self.style.get("subtitle_font", "sans-serif")
            ),
        )

        if self.portrait:
            self.full_ass_head = portrait_head(self.full_ass_head)

    def card_on(self, kind):
        """そのカード(opening / chapter / recap / summary / ending / outro)を出すか。summary は compact のときだけ、chapter と recap は compact でないときだけ"""
        if kind == "summary":
            return self.compact
        if self.compact and kind in ("chapter", "recap"):
            return False
        return not self.full or kind in self.full_cards

    def need_digest(self):
        if not self.digest.is_dir():
            die(f"{self.digest} がない。先に init を実行する")
        self.work.mkdir(exist_ok=True)

    def need_external(self, what):
        """外部 API を使う前に、送ってよいと確認済みかを見る"""
        if self.cfg["external_api"] != "allow":
            die(
                f"{what} は外部 API に内容を送る。このプロジェクトではまだ確認が取れていない(external_api: {self.cfg['external_api']})。\n"
                f"ユーザーに「ナレーション原稿と音楽の指示を Google(Gemini)に送ってよいか」を確認し、答えを {self.digesta} の冒頭の設定に\n"
                "external_api: allow(送ってよい)か external_api: deny(送らない。macOS の音声・BGM なしになる)として書いてから、もう一度実行する"
            )

    def media(self, kinds=VIDEO_EXT, required=True):
        """録画(または音声)のファイル。required=False なら、ないときは None を返す"""
        if self.cfg.get("video"):
            return self.root / self.cfg["video"]
        vs = sorted(p for p in self.root.iterdir() if p.suffix.lower() in kinds)
        if not vs and not required:
            return None
        if len(vs) != 1:
            die(
                f"録画ファイルが {len(vs)} 個ある({'/'.join(kinds)})。会議の digesta.md の設定に video: ファイル名 を書いて指定する"
            )
        return vs[0]

    @property
    def video(self):
        return self.media(VIDEO_EXT)

    # 成果物のファイル名。設定の file_names で切り替える(例: 2026-10-02_digest.mp4 / 2026-10-02_ダイジェスト.mp4)
    FILE_NAMES: ClassVar = {
        "en": {
            "minutes": "summary",
            "image": "graphic",
            "movie": "digest",
            "thumb": "thumbnail",
            "chapter": "ch",
            "deck": "deck",
        },
        "ja": {
            "minutes": "要約",
            "image": "グラレコ",
            "movie": "ダイジェスト",
            "thumb": "サムネイル",
            "chapter": "章",
            "deck": "資料",
        },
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
            ch.setdefault("who", "")
            ch.setdefault("face", [])
            if ch.get("color") not in CHAPTER_COLORS:
                die(
                    f"episode.yaml: {i + 1}章の color は coral/magenta/orange/teal/blue/purple/green のどれか"
                )
            ch["topics"] = [
                {
                    "title": t["title"],
                    "icons": t.get("icons", []),
                    **({"slide": t["slide"]} if t.get("slide") else {}),
                    **({"slides": t["slides"]} if t.get("slides") else {}),
                }
                for t in cuts.get(i + 1, [])
            ]
        ep.setdefault("label", self.name)
        ep.setdefault("number", "")
        ep.setdefault("badge", "ダイジェスト")
        ep.setdefault("series", "")
        ep.setdefault("date", "")
        ep["credit"] = self.cfg["credit"]
        if s := ep.get("summary"):
            # 全体のまとめは、まとめカード(recap)を章の代わりにこれで描く。n: 0 は「章ではない」の印
            title = s.get("title") or "まとめ"
            ep["summary"] = {
                "who": "",
                "face": [],
                "color": "blue",
                **s,
                "n": 0,
                "title": ep["series"],
                "recap_title": title,
            }
            if ep["summary"]["color"] not in CHAPTER_COLORS:
                die(f"episode.yaml: summary の color は {'/'.join(CHAPTER_COLORS)} のどれか")
        if self.portrait:
            ep["accent"] = self.style.get("accent", "#215496")
        # 録画がない話題のスライド(lib/slide.html)が使う、スタイルの字幕フォントと背景色
        ep["slide_font"] = re.sub(
            r"\s+(Thin|Light|Regular|Medium|SemiBold|Bold|ExtraBold|Black)$",
            "",
            str(self.style.get("subtitle_font", "sans-serif")),
        )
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
        text = re.sub(r"<!--.*?-->", "", f.read_text(encoding="utf-8"), flags=re.DOTALL)
        # 読み替え: プロジェクトの用語集(../digesta.md) < 会議フォルダの用語集(digesta.md) < narration.md の「## 読み」
        cards, yomi = {}, {k: r["読み"] for k, r in glossary_terms(self).items() if r.get("読み")}
        for name, body in re.findall(
            r"^## +(\S+)[^\n]*\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE
        ):
            if name == "読み":
                for k, v in re.findall(r"^[-*] *(.+?) *[:=>→]+ *(.+?) *$", body, re.MULTILINE):
                    yomi[k] = v
            else:
                cards[name] = " ".join(body.split())
        # 自己紹介(## intro)は、オープニングのナレーションの頭で読む。書いた回だけ入る
        if "intro" in cards:
            intro = cards.pop("intro")
            cards = {
                "opening": (intro + " " + cards.get("opening", "")).strip(),
                **{k: v for k, v in cards.items() if k != "opening"},
            }
            self.has_intro = True
        return cards, yomi


def icon_source(ep):
    styled = ep.digest / f"icons.{ep.cfg['style']}.js"
    return styled if styled.exists() else ep.digest / "icons.js"
