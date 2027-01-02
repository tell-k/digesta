import base64
import io
import json
import time
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

KEY1 = "fake-key-000000000000000001"
KEY2 = "fake-key-000000000000000002"
LOCAL = """
def narrator(cfg, voice=None):
    if (voice or cfg["voice"]) != "Leda":
        return None
    return "mine", lambda text, dst: dst.write_text(text, encoding="utf-8")
"""


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """ホーム、環境変数、.env を探す場所を、テスト用の空のものに差し替える(本物のキーを読まない)"""
    from digestlib import narration

    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setattr(Path, "home", staticmethod(lambda: h))
    monkeypatch.setattr(narration, "EXHAUSTED", h / ".cache/digesta/gemini_exhausted.json")
    monkeypatch.setattr(narration, "ENV_DIRS", [])
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("DIGESTA_STYLES_PATH", raising=False)
    return h


@pytest.fixture
def home_env(home):
    """~/.config/digesta/gemini.env に中身を書く"""

    def write(text):
        f = home / ".config/digesta/gemini.env"
        f.parent.mkdir(parents=True)
        f.write_text(text, encoding="utf-8")
        return f

    return write


@pytest.fixture
def make_ep(tmp_path):
    """会議のフォルダ(digest/work つき)を作り、設定を渡して Ep を返す"""

    def make(**settings):
        from digestlib.common import Ep

        root = tmp_path / "proj" / "mtg"
        (root / "digest" / "work").mkdir(parents=True)
        (root / "digesta.md").write_text(
            "---\n" + yaml.safe_dump({"external_api": "allow", **settings}) + "---\n",
            encoding="utf-8",
        )
        return Ep(root)

    return make


@pytest.fixture
def urlopen(monkeypatch):
    """urllib の urlopen の代わり。渡した応答(bytes か例外)を順に返し、呼ばれた (Request, timeout) を記録する"""

    def fake(*answers):
        from digestlib import narration

        calls, rest = [], list(answers)

        def opener(req, timeout):
            calls.append((req, timeout))
            a = rest.pop(0)
            if isinstance(a, Exception):
                raise a
            return io.BytesIO(a)

        monkeypatch.setattr(narration.urllib.request, "urlopen", opener)
        return calls

    return fake


@pytest.fixture
def ffmpeg(monkeypatch):
    """common.run(ffmpeg / say)の代わり。最後の引数のファイルを書き、コマンドを記録する"""
    from digestlib import narration

    cmds = []

    def fake(cmd):
        cmds.append([str(c) for c in cmd])
        Path(cmd[-1] if cmd[0] == "ffmpeg" else cmd[-2]).write_bytes(b"made")

    monkeypatch.setattr(narration, "run", fake)
    return cmds


@pytest.fixture
def put():
    """鍵つきのファイルを置く"""

    def fake(path, key):
        from digestlib.common import mark

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"old")
        mark(path, key)

    return fake


def http_error(code, text):
    return urllib.error.HTTPError(
        "https://example.invalid", code, "error", {}, io.BytesIO(text.encode())
    )


class TestDotenvValue:
    @pytest.fixture
    def target(self):
        from digestlib.narration import dotenv_value

        return dotenv_value

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ('# メモ\nexport NAME = "a b"\n', "a b"),
            ("OTHER=1\nNAME=abc # 注\n", "abc"),
            ("OTHER=1\n", None),
        ],
    )
    def test_reads_value_of_name(self, target, tmp_path, text, expected):
        # arrange
        f = tmp_path / ".env"
        f.write_text(text, encoding="utf-8")

        # act
        actual = target(f, "NAME")

        # assert
        assert actual == expected


class TestGeminiKeySource:
    @pytest.fixture
    def target(self):
        from digestlib.narration import gemini_key_source

        return gemini_key_source

    def test_reads_first_dotenv_that_has_key(self, target, tmp_path, monkeypatch):
        # arrange
        from digestlib import narration

        dirs = [tmp_path / "none", tmp_path / "empty", tmp_path / "empty", tmp_path / "proj"]
        for d in dirs[1:]:
            d.mkdir(exist_ok=True)
        (dirs[1] / ".env").write_text("OTHER=1\n", encoding="utf-8")
        (dirs[3] / ".env").write_text(f"GOOGLE_API_KEY={KEY1}\n", encoding="utf-8")
        monkeypatch.setattr(narration, "ENV_DIRS", dirs)
        monkeypatch.setenv("GEMINI_API_KEY", KEY2)

        # act
        actual = target()

        # assert
        assert actual == (KEY1, f"{dirs[3] / '.env'}(GOOGLE_API_KEY)")

    def test_reads_environment_variable(self, target, monkeypatch):
        # arrange
        monkeypatch.setenv("GOOGLE_API_KEY", KEY1)

        # act
        actual = target()

        # assert
        assert actual == (KEY1, "環境変数 GOOGLE_API_KEY")

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (f"GEMINI_API_KEY={KEY1}\n", KEY1),
            (f"# 古いキー\n\n'{KEY1}'\n{KEY2}\n", KEY1),
            ("# メモだけ\n", None),
        ],
    )
    def test_reads_file_in_home(self, target, home_env, text, expected):
        # arrange
        f = home_env(text)

        # act
        actual = target()

        # assert
        assert actual == (expected, str(f))

    def test_returns_none_without_key(self, target):
        # act
        actual = target()

        # assert
        assert actual == (None, None)


class TestGeminiKeys:
    @pytest.fixture
    def target(self):
        from digestlib.narration import gemini_keys

        return gemini_keys

    def test_returns_only_first_key_without_file_in_home(self, target, monkeypatch):
        # arrange
        monkeypatch.setenv("GEMINI_API_KEY", KEY1)

        # act
        actual = target()

        # assert
        assert actual == [KEY1]

    def test_adds_spare_keys_of_file_in_home(self, target, home_env):
        # arrange
        home_env(f"export GEMINI_API_KEY='{KEY1}'\n# メモ\n\n{KEY2}\n")

        # act
        actual = target()

        # assert
        assert actual == [KEY1, KEY2]

    def test_dies_without_key(self, target):
        # act
        with pytest.raises(SystemExit) as e:
            target()

        # assert
        assert str(e.value).startswith("エラー: Gemini の API キーがない。")

    def test_dies_when_key_has_bad_form(self, target, home_env):
        # arrange
        f = home_env(f"{KEY1}\nshort key\n")

        # act
        with pytest.raises(SystemExit) as e:
            target()

        # assert
        assert str(e.value).split("。")[0] == (
            f"エラー: Gemini の API キー(2 本目)の形式がおかしい({f})"
        )


class TestKid:
    @pytest.fixture
    def target(self):
        from digestlib.narration import _kid

        return _kid

    def test_returns_short_hash_without_key_itself(self, target):
        # act
        actual = target(KEY1)

        # assert
        assert (len(actual), actual in KEY1, actual == target(KEY2)) == (12, False, False)


class TestExhausted:
    @pytest.fixture
    def target(self):
        from digestlib.narration import _exhausted

        return _exhausted

    def test_returns_empty_without_file(self, target):
        # act
        actual = target()

        # assert
        assert actual == {}

    def test_drops_keys_whose_time_has_passed(self, target):
        # arrange
        from digestlib import narration

        later = time.time() + 3600
        narration.EXHAUSTED.parent.mkdir(parents=True)
        narration.EXHAUSTED.write_text(json.dumps({"old": 1.0, "new": later}))

        # act
        actual = target()

        # assert
        assert actual == {"new": later}


class TestMarkExhausted:
    @pytest.fixture
    def target(self):
        from digestlib.narration import _mark_exhausted

        return _mark_exhausted

    def test_writes_hash_and_reset_time_within_a_day(self, target):
        # arrange
        from digestlib import narration

        # act
        target(KEY1)

        # assert
        saved = json.loads(narration.EXHAUSTED.read_text())
        left = saved[narration._kid(KEY1)] - time.time()
        assert (list(saved), 0 < left <= 25 * 3600) == ([narration._kid(KEY1)], True)


class TestGeminiPost:
    @pytest.fixture
    def target(self):
        from digestlib.narration import gemini_post

        return gemini_post

    @pytest.fixture(autouse=True)
    def sleeps(self, monkeypatch):
        """time.sleep の代わり。待った秒数を記録する"""
        from digestlib import narration

        waited = []
        monkeypatch.setattr(narration.time, "sleep", waited.append)
        return waited

    def test_posts_body_with_key_in_header(self, target, urlopen, monkeypatch):
        # arrange
        monkeypatch.setenv("GEMINI_API_KEY", KEY1)
        calls = urlopen(b'{"ok": 1}')

        # act
        actual = target("https://example.invalid/x", {"a": 1}, "テスト", timeout=5)

        # assert
        req, timeout = calls[0]
        assert {
            "result": actual,
            "url": req.full_url,
            "body": json.loads(req.data),
            "key": req.get_header("X-goog-api-key"),
            "timeout": timeout,
        } == {
            "result": {"ok": 1},
            "url": "https://example.invalid/x",
            "body": {"a": 1},
            "key": KEY1,
            "timeout": 5,
        }

    def test_dies_on_error_other_than_429(self, target, urlopen, monkeypatch):
        # arrange
        monkeypatch.setenv("GEMINI_API_KEY", KEY1)
        urlopen(http_error(400, "bad request"))

        # act
        with pytest.raises(SystemExit) as e:
            target("https://example.invalid/x", {}, "テスト", timeout=5, hint="(ヒント)")

        # assert
        assert str(e.value) == "エラー: テスト HTTP 400: bad request(ヒント)"

    def test_switches_to_next_key_on_daily_limit(self, target, urlopen, home_env):
        # arrange
        from digestlib import narration

        home_env(f"{KEY1}\n{KEY2}\n")
        calls = urlopen(http_error(429, "Quota exceeded: requests per day"), b'{"ok": 2}')

        # act
        actual = target("https://example.invalid/x", {}, "テスト", timeout=5)

        # assert
        assert {
            "result": actual,
            "keys": [req.get_header("X-goog-api-key") for req, _ in calls],
            "exhausted": list(narration._exhausted()),
        } == {"result": {"ok": 2}, "keys": [KEY1, KEY2], "exhausted": [narration._kid(KEY1)]}

    def test_waits_and_sends_again_on_minute_limit(self, target, urlopen, sleeps, monkeypatch):
        # arrange
        monkeypatch.setenv("GEMINI_API_KEY", KEY1)
        urlopen(
            http_error(429, "Please retry in 12.5s."),
            http_error(429, '"retryDelay": "3s"'),
            http_error(429, "too many requests"),
            b'{"ok": 3}',
        )

        # act
        actual = target("https://example.invalid/x", {}, "テスト", timeout=5)

        # assert
        assert (actual, sleeps) == ({"ok": 3}, [13.5, 4.0, 30])

    def test_dies_when_minute_limit_continues_on_every_key(
        self, target, urlopen, sleeps, monkeypatch
    ):
        # arrange
        monkeypatch.setenv("GEMINI_API_KEY", KEY1)
        urlopen(*[http_error(429, "too many requests") for _ in range(6)])

        # act
        with pytest.raises(SystemExit) as e:
            target("https://example.invalid/x", {}, "テスト", timeout=5)

        # assert
        assert (str(e.value), len(sleeps)) == (
            "エラー: テスト: すべてのキー(1 本)が上限に達した",
            6,
        )

    def test_dies_when_every_key_is_exhausted(self, target, monkeypatch):
        # arrange
        from digestlib import narration

        monkeypatch.setenv("GEMINI_API_KEY", KEY1)
        narration._mark_exhausted(KEY1)

        # act
        with pytest.raises(SystemExit) as e:
            target("https://example.invalid/x", {}, "テスト", timeout=5)

        # assert
        assert str(e.value).startswith("エラー: テスト: どのキーも今日の上限に達している")


class TestGeminiAudio:
    @pytest.fixture
    def target(self):
        from digestlib.narration import gemini_audio

        return gemini_audio

    @pytest.fixture
    def post(self, monkeypatch):
        """gemini_post の代わり。渡した応答を返す"""

        def fake(res):
            from digestlib import narration

            monkeypatch.setattr(narration, "gemini_post", lambda url, body, what, timeout: res)

        return fake

    def test_returns_last_audio_of_model_output(self, target, post):
        # arrange
        post(
            {
                "steps": [
                    {"type": "thought", "content": [{"type": "audio", "data": "eA=="}]},
                    {
                        "type": "model_output",
                        "content": [
                            {"type": "text", "text": "x"},
                            {"type": "audio", "data": base64.b64encode(b"RIFF").decode()},
                        ],
                    },
                ]
            }
        )

        # act
        actual = target({}, "Gemini TTS")

        # assert
        assert actual == b"RIFF"

    def test_dies_without_audio(self, target, post):
        # arrange
        post({"steps": []})

        # act
        with pytest.raises(SystemExit) as e:
            target({}, "Gemini TTS")

        # assert
        assert str(e.value) == 'エラー: Gemini TTS: 音声が返ってこなかった: {"steps": []}'


class TestTts:
    @pytest.fixture
    def target(self):
        from digestlib.narration import tts

        return tts

    def test_writes_audio_of_gemini(self, target, make_ep, tmp_path, monkeypatch):
        # arrange
        from digestlib import narration

        ep, dst, bodies = make_ep(), tmp_path / "a.wav", []
        monkeypatch.setattr(
            narration, "gemini_audio", lambda body, what: bodies.append(body) or b"RIFF"
        )

        # act
        target(ep, "こんにちは", dst, voice="Kore")

        # assert
        assert {
            "audio": dst.read_bytes(),
            "text": bodies[0]["input"][0]["content"][0]["text"],
            "voice": bodies[0]["generation_config"]["speech_config"],
        } == {"audio": b"RIFF", "text": "こんにちは", "voice": [{"voice": "Kore"}]}

    def test_writes_audio_of_voicevox(self, target, make_ep, tmp_path, urlopen):
        # arrange
        ep, dst = make_ep(narration="voicevox"), tmp_path / "a.wav"
        calls = urlopen(json.dumps({"kana": "コンニチワ"}).encode(), b"RIFF")

        # act
        target(ep, "こんにちは", dst)

        # assert
        query = json.loads(calls[1][0].data)
        assert {
            "audio": dst.read_bytes(),
            "urls": [req.full_url for req, _ in calls],
            "query": (query["kana"], query["speedScale"]),
        } == {
            "audio": b"RIFF",
            "urls": [
                "http://127.0.0.1:50021/audio_query?text=%E3%81%93%E3%82%93%E3%81%AB%E3%81%A1%E3%81%AF&speaker=2",
                "http://127.0.0.1:50021/synthesis?speaker=2",
            ],
            "query": ("コンニチワ", 1.08),
        }

    def test_dies_when_voicevox_is_down(self, target, make_ep, tmp_path, urlopen):
        # arrange
        ep = make_ep(narration="voicevox")
        urlopen(urllib.error.URLError("refused"))

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, "こんにちは", tmp_path / "a.wav")

        # assert
        assert str(e.value).startswith("エラー: VOICEVOX エンジンに繋がらない。")

    def test_runs_say_command(self, target, make_ep, tmp_path, ffmpeg):
        # arrange
        ep, dst = make_ep(narration="say"), tmp_path / "a.wav"

        # act
        target(ep, "こんにちは", dst)

        # assert
        assert ffmpeg == [
            ["say", "-v", "Kyoko", "-r", "185", "--data-format=LEI16@48000", "-o", str(dst)]
            + ["こんにちは"]
        ]

    def test_lets_local_file_write_audio(self, target, make_ep, tmp_path, no_local):
        # arrange
        no_local.write_text(LOCAL, encoding="utf-8")
        ep, dst = make_ep(external_api="ask"), tmp_path / "a.wav"

        # act
        target(ep, "こんにちは", dst)

        # assert
        assert dst.read_text(encoding="utf-8") == "こんにちは"

    def test_dies_on_unknown_engine(self, target, make_ep, tmp_path):
        # arrange
        ep = make_ep(narration="robot")

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, "こんにちは", tmp_path / "a.wav")

        # assert
        assert str(e.value) == "エラー: narration の値が不正: robot"


class TestNarrKey:
    @pytest.fixture
    def target(self):
        from digestlib.narration import narr_key

        return narr_key

    def test_changes_with_text_and_voice_settings(self, target, make_ep):
        # arrange
        ep = make_ep()
        before = target(ep, "こんにちは")
        ep.cfg["voice"] = "Kore"

        # act
        actual = {before, target(ep, "こんばんは"), target(ep, "こんにちは")}

        # assert
        assert len(actual) == 3

    def test_changes_when_local_file_reads(self, target, make_ep, no_local):
        # arrange
        ep = make_ep()
        before = target(ep, "こんにちは")
        no_local.write_text(LOCAL, encoding="utf-8")

        # act
        actual = target(ep, "こんにちは")

        # assert
        assert actual != before


class TestVoiceFiles:
    @pytest.fixture
    def target(self):
        from digestlib.narration import voice_files

        return voice_files

    @pytest.mark.parametrize(("speed", "same_key"), [(1.0, True), (1.5, False)])
    def test_returns_paths_and_keys(self, target, make_ep, speed, same_key):
        # arrange
        from digestlib.narration import narr_key

        ep = make_ep(narration_speed=speed)

        # act
        dst, key, raw, base = target(ep, "opening", "こんにちは")

        # assert
        assert (dst, raw, base, key == base) == (
            ep.work / "narr" / "opening.wav",
            ep.work / "narr_raw" / "opening.wav",
            narr_key(ep, "こんにちは"),
            same_key,
        )


class TestVoiceReady:
    @pytest.fixture
    def target(self):
        from digestlib.narration import voice_ready

        return voice_ready

    @pytest.mark.parametrize(("has_raw", "expected"), [(True, True), (False, False)])
    def test_tells_whether_voice_exists(self, target, make_ep, put, has_raw, expected):
        # arrange
        from digestlib.narration import voice_files

        ep = make_ep(narration_speed=1.5)
        _, _, raw, base = voice_files(ep, "opening", "こんにちは")
        if has_raw:
            put(raw, base)

        # act
        actual = target(ep, "opening", "こんにちは")

        # assert
        assert actual is expected


class TestVoiceSec:
    @pytest.fixture
    def target(self):
        from digestlib.narration import voice_sec

        return voice_sec

    @pytest.mark.parametrize(("has", "expected"), [("dst", 3.0), ("raw", 1.5), (None, None)])
    def test_returns_seconds_at_current_speed(
        self, target, make_ep, put, monkeypatch, has, expected
    ):
        # arrange
        from digestlib import narration

        ep = make_ep(narration_speed=2)
        dst, key, raw, base = narration.voice_files(ep, "opening", "こんにちは")
        if has:
            put(*{"dst": (dst, key), "raw": (raw, base)}[has])
        monkeypatch.setattr(narration, "dur_of", lambda f: 3.0)

        # act
        actual = target(ep, "opening", "こんにちは")

        # assert
        assert actual == expected


class TestAtSpeed:
    @pytest.fixture
    def target(self):
        from digestlib.narration import at_speed

        return at_speed

    def test_copies_at_normal_speed(self, target, tmp_path):
        # arrange
        src, dst = tmp_path / "a.wav", tmp_path / "b.wav"
        src.write_bytes(b"RIFF")

        # act
        target(src, dst, 1)

        # assert
        assert dst.read_bytes() == b"RIFF"

    def test_changes_tempo_with_ffmpeg(self, target, tmp_path, ffmpeg):
        # arrange
        src, dst = tmp_path / "a.wav", tmp_path / "b.wav"

        # act
        target(src, dst, 1.5)

        # assert
        assert ffmpeg == [
            ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", "atempo=1.5"]
            + ["-c:a", "pcm_s16le", str(dst)]
        ]


class TestMakeVoice:
    @pytest.fixture
    def target(self):
        from digestlib.narration import make_voice

        return make_voice

    @pytest.fixture
    def spoken(self, monkeypatch):
        """tts の代わり。声のファイルを書き、読んだ文を記録する"""
        from digestlib import narration

        texts = []

        def fake(ep, text, dst):
            texts.append(text)
            dst.write_bytes(b"new")

        monkeypatch.setattr(narration, "tts", fake)
        return texts

    def test_does_nothing_when_voice_is_fresh(self, target, make_ep, put, spoken):
        # arrange
        from digestlib.narration import voice_files

        ep = make_ep()
        dst, key, _, _ = voice_files(ep, "opening", "こんにちは")
        put(dst, key)

        # act
        actual = target(ep, "opening", "こんにちは")

        # assert
        assert (actual, spoken, dst.read_bytes()) == ("", [], b"old")

    def test_synthesizes_again_when_forced(self, target, make_ep, put, spoken):
        # arrange
        from digestlib.common import fresh
        from digestlib.narration import voice_files

        ep = make_ep()
        dst, key, raw, base = voice_files(ep, "opening", "こんにちは")
        put(dst, key)

        # act
        actual = target(ep, "opening", "こんにちは", force=True)

        # assert
        assert (actual, spoken, dst.read_bytes(), fresh(raw, base), fresh(dst, key)) == (
            "合成",
            ["こんにちは"],
            b"new",
            True,
            True,
        )

    def test_reuses_voice_made_at_normal_speed(self, target, make_ep, put, spoken, ffmpeg):
        # arrange
        from digestlib.common import fresh
        from digestlib.narration import voice_files

        ep = make_ep(narration_speed=1.5)
        dst, key, raw, base = voice_files(ep, "opening", "こんにちは")
        put(dst, base)

        # act
        actual = target(ep, "opening", "こんにちは")

        # assert
        assert (actual, spoken, raw.read_bytes(), dst.read_bytes(), fresh(dst, key)) == (
            "速さ",
            [],
            b"old",
            b"made",
            True,
        )

    def test_changes_only_speed_when_raw_voice_is_fresh(self, target, make_ep, put, spoken):
        # arrange
        from digestlib.narration import voice_files

        ep = make_ep()
        dst, _, raw, base = voice_files(ep, "opening", "こんにちは")
        put(raw, base)

        # act
        actual = target(ep, "opening", "こんにちは")

        # assert
        assert (actual, spoken, dst.read_bytes()) == ("速さ", [], b"old")


class TestApplyYomi:
    @pytest.fixture
    def target(self):
        from digestlib.narration import apply_yomi

        return apply_yomi

    def test_replaces_longer_words_first_and_keeps_inside_of_english_words(self, target):
        # arrange
        yomi = {"AI": "エーアイ", "東京": "とうきょう", "東京都": "とうきょうと"}

        # act
        actual = target("OpenAI の AI を東京都で使う", yomi)

        # assert
        assert actual == "OpenAI の エーアイ をとうきょうとで使う"


class TestCmdNarration:
    @pytest.fixture
    def target(self):
        from digestlib.narration import cmd_narration

        return cmd_narration

    @pytest.fixture
    def voices(self, monkeypatch):
        """make_voice と dur_of の代わり。カード名ごとに「したこと」を返し、(名前, 読む文, force) を記録する"""

        def fake(**did):
            from digestlib import narration

            calls = []

            def make(ep, name, spoken, force):
                calls.append((name, spoken, force))
                return did.get(name, "")

            monkeypatch.setattr(narration, "make_voice", make)
            monkeypatch.setattr(narration, "dur_of", lambda f: 1.5)
            return calls

        return fake

    @pytest.fixture
    def script(self):
        """narration.md を書く"""

        def write(ep, *names):
            body = "".join(f"## {n}\n{n} の AI の話\n\n" for n in names)
            (ep.digest / "narration.md").write_text(
                body + "## 読み\n- AI: エーアイ\n", encoding="utf-8"
            )

        return write

    @pytest.mark.parametrize(
        ("quiet", "expected"), [(False, "narration: none(ナレーションなし)\n"), (True, "")]
    )
    def test_returns_nothing_without_narration(self, target, make_ep, capsys, quiet, expected):
        # arrange
        ep = make_ep(narration="none")

        # act
        actual = target(ep, SimpleNamespace(force=False), quiet=quiet)

        # assert
        assert (actual, capsys.readouterr().out) == ({}, expected)

    def test_dies_when_voicevox_has_no_credit(self, target, make_ep):
        # arrange
        ep = make_ep(narration="voicevox")

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(force=False))

        # assert
        assert str(e.value).startswith("エラー: VOICEVOX は規約でクレジット表記が必要。")

    def test_makes_voices_except_ending_without_image(
        self, target, make_ep, script, voices, capsys
    ):
        # arrange
        ep = make_ep()
        script(ep, "opening", "c1", "c2", "ending")
        calls = voices(opening="合成", c1="速さ")

        # act
        actual = target(ep, SimpleNamespace(force=True))

        # assert
        assert {
            "cards": list(actual),
            "calls": calls,
            "out": capsys.readouterr().out.splitlines()[:3],
        } == {
            "cards": ["opening", "c1", "c2", "ending"],
            "calls": [
                ("opening", "opening の エーアイ の話", True),
                ("c1", "c1 の エーアイ の話", True),
                ("c2", "c2 の エーアイ の話", True),
            ],
            "out": [
                "合成: opening   1.50s",
                "速さ: c1        1.50s",
                "ナレーション 4 本(gemini / Leda、1 倍速)。今回合成: opening。速さだけ変更: 1 本",
            ],
        }

    def test_makes_only_named_voices_quietly(self, target, make_ep, script, voices, capsys):
        # arrange
        ep = make_ep()
        script(ep, "opening", "ending")
        ep.out.mkdir()
        ep.image("1920").write_bytes(b"png")
        calls = voices()

        # act
        target(ep, SimpleNamespace(force=False, only="ending,c9"), quiet=True)

        # assert
        assert ([c[0] for c in calls], capsys.readouterr().out) == (["ending"], "")

    def test_reports_voices_whose_speed_changed_even_when_quiet(
        self, target, make_ep, script, voices, capsys
    ):
        # arrange
        ep = make_ep(narration="say", narration_speed=1.5)
        script(ep, "opening")
        voices(opening="速さ")

        # act
        target(ep, SimpleNamespace(force=False), quiet=True)

        # assert
        assert capsys.readouterr().out.splitlines() == [
            "速さ: opening   1.50s",
            "ナレーション 1 本(say、1.5 倍速)。今回合成: なし。速さだけ変更: 1 本",
        ]

    def test_reports_name_of_local_file_that_reads(
        self, target, make_ep, script, voices, capsys, no_local
    ):
        # arrange
        no_local.write_text(LOCAL, encoding="utf-8")
        ep = make_ep()
        script(ep, "opening")
        voices()

        # act
        target(ep, SimpleNamespace(force=False))

        # assert
        assert capsys.readouterr().out.splitlines() == [
            "ナレーション 1 本(gemini / Leda を mine で、1 倍速)。今回合成: なし"
        ]


class TestCmdVoices:
    @pytest.fixture
    def target(self):
        from digestlib.narration import cmd_voices

        return cmd_voices

    def test_dies_unless_narration_is_gemini(self, target, make_ep):
        # arrange
        ep = make_ep(narration="say")

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(args=["Kore"]))

        # assert
        assert str(e.value) == "エラー: 声のサンプルは narration: gemini のときだけ"

    def test_writes_sample_of_each_voice(self, target, make_ep, monkeypatch, capsys):
        # arrange
        from digestlib import narration

        ep, calls = make_ep(), []
        (ep.digest / "narration.md").write_text(
            "## opening\nAI の話\n\n## c1\n二つ目\n\n## c2\n三つ目\n\n## 読み\n- AI: エーアイ\n",
            encoding="utf-8",
        )

        def tts(ep, text, dst, voice):
            calls.append((text, voice))
            dst.write_bytes(b"RIFF")

        monkeypatch.setattr(narration, "tts", tts)
        monkeypatch.setattr(narration, "dur_of", lambda f: 2.0)

        # act
        target(ep, SimpleNamespace(args=["Kore", "Puck"]))

        # assert
        out = ep.work / "voice_samples"
        assert {
            "calls": calls,
            "files": sorted(f.name for f in out.iterdir()),
            "sample": (out / "Kore.wav").read_bytes(),
            "out": capsys.readouterr().out.splitlines()[0],
        } == {
            "calls": [("エーアイ の話 二つ目", "Kore"), ("エーアイ の話 二つ目", "Puck")],
            "files": ["Kore.wav", "Puck.wav"],
            "sample": b"RIFF",
            "out": f"Kore           2.0s → {out / 'Kore.wav'}",
        }
