"""ナレーション(音声合成)と Gemini の呼び出し"""

import base64
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .common import die, dur_of, fresh, local_narrator, mark, run, sha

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
                lines = [
                    l.strip() for l in f.read_text(encoding="utf-8", errors="replace").splitlines()
                ]
                lines = [l for l in lines if l and not l.startswith("#")]
                v = lines[0].strip("'\"") if lines else None
            return v, str(f)
    return None, None


def gemini_keys():
    """使ってよいキーを優先順にすべて返す。先頭は gemini_key_source() のキー。
    ~/.config/digesta/gemini.env は # で始まらない行をすべて予備のキーとして足す(日次の上限に達したら次へ切り替える)"""
    k, src = gemini_key_source()
    if not k:
        die(
            "Gemini の API キーがない。プロジェクトか会議のフォルダの .env に GEMINI_API_KEY=... と書く(~/.config/digesta/gemini.env でもよい)。中身は表示しないこと"
        )
    keys = [k]
    f = Path.home() / ".config/digesta/gemini.env"
    if f.is_file():
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            line = re.sub(r"^\s*(?:export\s+)?GEMINI_API_KEY\s*=\s*", "", line.strip()).strip("'\"")
            if line and not line.startswith("#") and line not in keys:
                keys.append(line)
    # 改行や空白を含むキーをそのまま送ると、HTTP ライブラリがエラー文の中にキー本体を表示してしまう。ここで止める
    for i, x in enumerate(keys, 1):
        if re.search(r"\s", x) or len(x) < 20:
            die(
                f"Gemini の API キー({i} 本目)の形式がおかしい({src if i == 1 else f})。1 行に 1 つのキーだけを書く(コメント行は # で始める)。中身は表示しないこと"
            )
    return keys


EXHAUSTED = (
    Path.home() / ".cache/digesta/gemini_exhausted.json"
)  # {キーのハッシュ: 使えるようになる時刻}。キー本体は書かない


def _kid(k):
    return hashlib.sha256(k.encode()).hexdigest()[:12]


def _exhausted():
    try:
        s = json.loads(EXHAUSTED.read_text())
    except (OSError, ValueError):
        return {}
    return {h: t for h, t in s.items() if t > time.time()}


def _mark_exhausted(k):
    # 日次の枠は太平洋時間の 0 時に戻る
    pt = datetime.now(ZoneInfo("America/Los_Angeles"))
    reset = (pt + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    EXHAUSTED.parent.mkdir(parents=True, exist_ok=True)
    EXHAUSTED.write_text(json.dumps(_exhausted() | {_kid(k): reset.timestamp()}))


def gemini_post(url, body, what, timeout, hint=""):
    """Gemini に POST して応答の JSON を返す。
    429 のうち日次の上限はそのキーを翌日まで外して次のキーへ、毎分の上限は指定の秒数だけ待って同じキーで送り直す"""
    dead = _exhausted()
    keys = [k for k in gemini_keys() if _kid(k) not in dead]
    if not keys:
        die(
            f"{what}: どのキーも今日の上限に達している(太平洋時間の 0 時に戻る。{EXHAUSTED} を消すとすぐに試し直す){hint}"
        )
    data = json.dumps(body).encode()
    for i, k in enumerate(keys, 1):
        for _ in range(6):
            req = urllib.request.Request(
                url, data=data, headers={"x-goog-api-key": k, "Content-Type": "application/json"}
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="replace")
                if e.code != 429:
                    die(f"{what} HTTP {e.code}: {msg[:600]}{hint}")
                if re.search(r"per ?day", msg, re.IGNORECASE):
                    _mark_exhausted(k)
                    print(
                        f"  {what}: キー {i}/{len(keys)} が今日の上限に達した。次のキーに切り替える",
                        file=sys.stderr,
                    )
                    break
                m = re.search(r"retry in ([\d.]+)\s*s|\"retryDelay\":\s*\"([\d.]+)s", msg)
                wait = float(m.group(1) or m.group(2)) + 1 if m else 30
                print(
                    f"  {what}: 毎分の上限(HTTP 429)。{wait:.0f} 秒待って送り直す", file=sys.stderr
                )
                time.sleep(wait)
        else:
            print(
                f"  {what}: キー {i}/{len(keys)} で毎分の上限が続いた。次のキーに切り替える",
                file=sys.stderr,
            )
    die(f"{what}: すべてのキー({len(keys)} 本)が上限に達した{hint}")


def gemini_media(body, what, kind, label, timeout):
    """Gemini に body を送り、応答の最後の kind(audio / image)をバイト列で返す。label はエラーに出す呼び名"""
    res = gemini_post(
        "https://generativelanguage.googleapis.com/v1beta/interactions", body, what, timeout=timeout
    )
    found = [
        c
        for s in res.get("steps", [])
        if s.get("type") == "model_output"
        for c in s.get("content", [])
        if c.get("type") == kind
    ]
    if not found:
        die(f"{what}: {label}が返ってこなかった: " + json.dumps(res, ensure_ascii=False)[:600])
    return base64.b64decode(found[-1]["data"])


def gemini_audio(body, what):
    return gemini_media(body, what, "audio", "音声", 900)


def tts(ep, text, dst, voice=None):
    c, eng = ep.cfg, ep.cfg["narration"]
    local = local_narrator(c, voice)
    if local:
        local[1](text, dst)
    elif eng == "gemini":
        ep.need_external("Gemini TTS のナレーション")
        dst.write_bytes(
            gemini_audio(
                {
                    "model": c["gemini_tts_model"],
                    "input": [
                        {
                            "type": "user_input",
                            "content": [
                                {
                                    "type": "text",
                                    "text": text,
                                    "annotations": [
                                        {"type": "speech_metadata", "style": c["voice_style"]}
                                    ],
                                }
                            ],
                        }
                    ],
                    "response_format": {"type": "audio", "mime_type": "audio/wav"},
                    "generation_config": {"speech_config": [{"voice": voice or c["voice"]}]},
                },
                "Gemini TTS",
            )
        )
    elif eng == "voicevox":
        vv, sp = "http://127.0.0.1:50021", c["voicevox_speaker"]
        try:
            q = urllib.parse.urlencode({"text": text, "speaker": sp})
            with urllib.request.urlopen(
                urllib.request.Request(f"{vv}/audio_query?{q}", method="POST"), timeout=60
            ) as r:
                query = json.load(r)
        except urllib.error.URLError:
            die(
                "VOICEVOX エンジンに繋がらない。起動する: docker run -d --name voicevox_digesta -p 127.0.0.1:50021:50021 voicevox/voicevox_engine:cpu-latest"
            )
        query.update(
            {
                "speedScale": 1.08,
                "intonationScale": 1.15,
                "prePhonemeLength": 0.05,
                "postPhonemeLength": 0.1,
                "outputSamplingRate": 48000,
            }
        )
        print("   読み:", query["kana"])
        req = urllib.request.Request(
            f"{vv}/synthesis?speaker={sp}",
            data=json.dumps(query).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=300) as r:
            dst.write_bytes(r.read())
    elif eng == "say":
        run(
            ["say", "-v", c["say_voice"], "-r", "185", "--data-format=LEI16@48000", "-o", dst, text]
        )
    else:
        die(f"narration の値が不正: {eng}")


def narr_key(ep, text):
    c = ep.cfg
    local = local_narrator(c)
    return sha(
        c["narration"],
        c["voice"],
        c["voice_style"],
        c["gemini_tts_model"],
        c["voicevox_speaker"],
        c["say_voice"],
        text,
        *(local[:1] if local else ()),
    )


def voice_files(ep, name, spoken):
    """(使う音声, その鍵, 合成したままの声, その鍵)。合成したままの声は work/narr_raw/ に残し、速さを変えても合成し直さない"""
    base = narr_key(ep, spoken)
    return (
        ep.work / "narr" / f"{name}.wav",
        base if ep.speed == 1 else sha(base, ep.speed),
        ep.work / "narr_raw" / f"{name}.wav",
        base,
    )


def voice_ready(ep, name, spoken):
    """声がもうあるか(速さを変えるだけで済む場合も含む)"""
    dst, key, raw, base = voice_files(ep, name, spoken)
    return fresh(dst, key) or fresh(dst, base) or fresh(raw, base)


def voice_sec(ep, name, spoken):
    """いまの設定の速さで読んだときの声の長さ(秒)。声がまだなければ None"""
    dst, key, raw, base = voice_files(ep, name, spoken)
    if fresh(dst, key):
        return dur_of(dst)
    return next((dur_of(f) / ep.speed for f in (raw, dst) if fresh(f, base)), None)


def at_speed(src, dst, speed):
    """声の高さを変えずに、読む速さだけを変える"""
    if speed == 1:
        shutil.copyfile(src, dst)
    else:
        run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-i",
                src,
                "-af",
                f"atempo={speed}",
                "-c:a",
                "pcm_s16le",
                dst,
            ]
        )


def make_voice(ep, name, spoken, force=False):
    """使う音声を作り、したことを返す(「合成」「速さ」。何もしなければ空)"""
    dst, key, raw, base = voice_files(ep, name, spoken)
    if not force and fresh(dst, key):
        return ""
    did = "速さ"
    for f in (dst, raw):
        f.parent.mkdir(exist_ok=True)
    if force or not fresh(raw, base):
        if not force and fresh(dst, base):
            shutil.copyfile(dst, raw)  # 等倍で作ってあった声を元にする
        else:
            tts(ep, spoken, raw)
            did = "合成"
        mark(raw, base)
    at_speed(raw, dst, ep.speed)
    mark(dst, key)
    return did


def apply_yomi(text, yomi):
    """長い語から順に読み替える。英字で始まる/終わる語は、前後が英字のとき(単語の途中)は置き換えない(OpenAI の AI など)"""
    for k in sorted(yomi, key=len, reverse=True):
        pat = (
            ("(?<![A-Za-z])" if k[:1].isascii() and k[:1].isalpha() else "")
            + re.escape(k)
            + ("(?![A-Za-z])" if k[-1:].isascii() and k[-1:].isalpha() else "")
        )
        text = re.sub(pat, lambda m, v=yomi[k]: v, text)
    return text


def cmd_narration(ep, a, quiet=False):
    ep.need_digest()
    if ep.cfg["narration"] == "none":
        if not quiet:
            print("narration: none(ナレーションなし)")
        return {}
    if ep.cfg["narration"] == "voicevox" and not ep.cfg["credit"]:
        die(
            "VOICEVOX は規約でクレジット表記が必要。digesta.md の設定に credit: ナレーション VOICEVOX:キャラ名 を書く"
        )
    cards, yomi = ep.narration()
    only = set(a.only.split(",")) if getattr(a, "only", None) else None
    made, sped = [], []
    for name, text in cards.items():
        if name == "ending" and not ep.image("1920").exists():
            continue  # グラレコがないと ending カードは入らないので、使わない音声を作らない(Gemini の呼び出しを 1 回減らす)
        if only and name not in only:
            continue
        did = make_voice(ep, name, apply_yomi(text, yomi), a.force)
        if did:
            (made if did == "合成" else sped).append(name)
            print(f"{did}: {name:8s} {dur_of(ep.work / 'narr' / f'{name}.wav'):5.2f}s")
    if not quiet or made or sped:
        print(
            f"ナレーション {len(cards)} 本({ep.cfg['narration']}"
            + (f" / {ep.cfg['voice']}" if ep.cfg["narration"] == "gemini" else "")
            + (f" を {local[0]} で" if (local := local_narrator(ep.cfg)) else "")
            + f"、{ep.speed:g} 倍速)。今回合成: {', '.join(made) or 'なし'}"
            + (f"。速さだけ変更: {len(sped)} 本" if sped else "")
        )
        if made:
            print(
                "読みの確認: uv run asr.py check-narration <dir>(読み間違いがあれば narration --only 名前 --force で作り直す)"
            )
    return cards


def cmd_voices(ep, a):
    ep.need_digest()
    if ep.cfg["narration"] != "gemini":
        die("声のサンプルは narration: gemini のときだけ")
    cards, yomi = ep.narration()
    text = apply_yomi(" ".join(list(cards.values())[:2]), yomi)
    out = ep.work / "voice_samples"
    out.mkdir(exist_ok=True)
    for v in a.args:
        raw = out / f"{v}.raw.wav"
        tts(ep, text, raw, voice=v)
        at_speed(raw, out / f"{v}.wav", ep.speed)
        raw.unlink()
        print(f"{v:12s} {dur_of(out / f'{v}.wav'):5.1f}s → {out / f'{v}.wav'}")
