"""ナレーション(音声合成)と Gemini の呼び出し"""
import base64, json, os, re, urllib.error, urllib.parse, urllib.request
from pathlib import Path

from .common import die, dur_of, fresh, mark, run, sha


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
