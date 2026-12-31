import base64
import hashlib
import json
import subprocess
import sys
import types
import wave
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
import yaml


def seg(start, end, text, words=()):
    """faster-whisper の Segment と同じ形(start / end / text / words)の偽物"""
    return NS(
        start=start,
        end=end,
        text=text,
        words=[NS(start=a, end=b, word=w) for a, b, w in words],
    )


def flat(segs):
    """比べやすいように、Segment の並びをタプルの並びにする"""
    return [(s.start, s.end, s.text, [(w.start, w.end, w.word) for w in s.words]) for s in segs]


class FakeWhisper:
    """WhisperModel の代わり。transcribe は (Segment のイテレータ, 情報) を返す"""

    def __init__(self, segs):
        self.segs = segs
        self.calls = []

    def transcribe(self, samples, **kw):
        self.calls.append((len(samples), kw))
        return iter(self.segs), None


@pytest.fixture
def root(tmp_path):
    """会議のフォルダ(digest/work まで作ってある)"""
    d = tmp_path / "mtg"
    (d / "digest/work").mkdir(parents=True)
    return d


@pytest.fixture
def work(root):
    return root / "digest/work"


class TestAudio:
    @pytest.fixture
    def target(self):
        from asr import audio

        return audio

    def test_reads_samples_through_ffmpeg(self, target, monkeypatch):
        # arrange
        seen = []

        def fake(cmd, capture_output, check):
            seen.append(cmd)
            return NS(stdout=np.array([0, 16384, -32768], dtype=np.int16).tobytes())

        monkeypatch.setattr(subprocess, "run", fake)

        # act
        actual = target(Path("a.wav"))

        # assert
        assert (actual.tolist(), actual.dtype, seen[0][3:5]) == (
            [0.0, 0.5, -1.0],
            np.float32,
            ["-i", "a.wav"],
        )


class TestModel:
    @pytest.fixture
    def target(self, monkeypatch):
        import asr

        monkeypatch.setitem(
            sys.modules,
            "faster_whisper",
            types.SimpleNamespace(WhisperModel=lambda name, **kw: (name, kw)),
        )
        self.lowered = []
        monkeypatch.setattr(asr, "lower_priority", lambda: self.lowered.append(True))
        monkeypatch.setattr(asr.os, "cpu_count", lambda: 8)
        for name in ("DIGESTA_ASR_DEVICE", "DIGESTA_ASR_COMPUTE", "DIGESTA_ASR_THREADS"):
            monkeypatch.delenv(name, raising=False)
        return asr.model

    @pytest.mark.parametrize(
        ("cuda", "expected"),
        [
            (True, {"device": "cuda", "compute_type": "float16", "cpu_threads": 4}),
            (False, {"device": "cpu", "compute_type": "int8", "cpu_threads": 4}),
        ],
    )
    def test_chooses_device_by_gpu_check(self, target, monkeypatch, cuda, expected):
        # arrange
        monkeypatch.setattr("asr.cuda_works", lambda: cuda)

        # act
        actual = target()

        # assert
        assert (actual, self.lowered) == (("large-v3-turbo", expected), [True])

    def test_follows_environment_variables(self, target, monkeypatch):
        # arrange
        monkeypatch.setenv("DIGESTA_ASR_DEVICE", "cpu")
        monkeypatch.setenv("DIGESTA_ASR_COMPUTE", "float32")
        monkeypatch.setenv("DIGESTA_ASR_THREADS", "2")

        # act
        actual = target()

        # assert
        assert actual == (
            "large-v3-turbo",
            {"device": "cpu", "compute_type": "float32", "cpu_threads": 2},
        )


class TestCudaWorks:
    @pytest.fixture
    def target(self):
        from asr import cuda_works

        return cuda_works

    @pytest.fixture
    def gpus(self, monkeypatch):
        """ctranslate2 の代わり。見つかる GPU の数を渡す"""

        def fake(count):
            monkeypatch.setitem(sys.modules, "ctranslate2", NS(get_cuda_device_count=lambda: count))

        return fake

    def test_returns_false_without_gpu(self, target, gpus, capsys):
        # arrange
        gpus(0)

        # act
        actual = target()

        # assert
        assert (actual, capsys.readouterr().out) == (False, "")

    @pytest.mark.parametrize(
        ("result", "expected"),
        [
            (NS(returncode=0, stderr=""), (True, "GPU(cuda)で文字起こしする\n")),
            (
                NS(returncode=1, stderr="Traceback\nlibcudnn がない\n"),
                (
                    False,
                    "GPU はあるが使えないので CPU で起こす(CUDA 12 と cuDNN 9 が要る): libcudnn がない\n",
                ),
            ),
            (
                NS(returncode=-11, stderr=""),
                (
                    False,
                    "GPU はあるが使えないので CPU で起こす(CUDA 12 と cuDNN 9 が要る): 終了コード -11\n",
                ),
            ),
        ],
    )
    def test_tries_transcription_in_another_process(
        self, target, gpus, monkeypatch, capsys, result, expected
    ):
        # arrange
        gpus(1)
        monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: result)

        # act
        actual = target()

        # assert
        assert (actual, capsys.readouterr().out) == expected

    def test_returns_false_when_check_does_not_finish(self, target, gpus, monkeypatch, capsys):
        # arrange
        gpus(1)

        def fake(cmd, **kw):
            raise subprocess.TimeoutExpired(cmd, kw["timeout"])

        monkeypatch.setattr(subprocess, "run", fake)

        # act
        actual = target()

        # assert
        assert (actual, capsys.readouterr().out) == (
            False,
            "GPU はあるが使えないので CPU で起こす(CUDA 12 と cuDNN 9 が要る): 確認が終わらない\n",
        )


class TestTranscribe:
    @pytest.fixture
    def target(self):
        from asr import transcribe

        return transcribe

    def test_loads_model_on_first_use(self, target, monkeypatch):
        # arrange
        import asr

        whisper = FakeWhisper(
            [
                seg(0.0, 1.0, "はい", [(0.0, 1.0, "はい")]),
                NS(start=1.0, end=2.0, text="え", words=None),
            ]
        )
        monkeypatch.setattr(asr, "ASR_CACHE", None)
        monkeypatch.setattr(asr, "_model", None)
        monkeypatch.setattr(asr, "model", lambda: whisper)

        # act
        actual = target(np.zeros(16000, dtype=np.float32), language="ja")

        # assert
        assert (flat(actual), whisper.calls) == (
            [(0.0, 1.0, "はい", [(0.0, 1.0, "はい")]), (1.0, 2.0, "え", [])],
            [(16000, {"language": "ja"})],
        )

    def test_returns_cached_result_for_same_audio(self, target, monkeypatch, tmp_path):
        # arrange
        import asr

        whisper = FakeWhisper([seg(0.0, 1.0, "はい", [(0.0, 1.0, "はい")])])
        monkeypatch.setattr(asr, "ASR_CACHE", tmp_path / "asr_cache")
        monkeypatch.setattr(asr, "_model", whisper)
        samples = np.zeros(16000, dtype=np.float32)

        # act
        first = target(samples, language="ja")
        second = target(samples, language="ja")

        # assert
        assert (
            flat(first),
            flat(second),
            len(whisper.calls),
            len(list(asr.ASR_CACHE.iterdir())),
        ) == (
            [(0.0, 1.0, "はい", [(0.0, 1.0, "はい")])],
            [(0.0, 1.0, "はい", [(0.0, 1.0, "はい")])],
            1,
            1,
        )


class TestLowerPriority:
    @pytest.fixture
    def target(self):
        from asr import lower_priority

        return lower_priority

    def test_lowers_niceness(self, target, monkeypatch):
        # arrange
        import asr

        seen = []
        monkeypatch.setattr(asr.os, "nice", seen.append)

        # act
        target()

        # assert
        assert seen == [10]

    def test_ignores_refusal_of_os(self, target, monkeypatch):
        # arrange
        import asr

        seen = []

        def fake(n):
            seen.append(n)
            raise PermissionError

        monkeypatch.setattr(asr.os, "nice", fake)

        # act
        actual = target()

        # assert
        assert (actual, seen) == (None, [10])

    def test_sets_below_normal_class_on_windows(self, target, monkeypatch):
        # arrange
        import ctypes

        import asr

        seen = []
        kernel = NS(GetCurrentProcess=lambda: "handle", SetPriorityClass=lambda *a: seen.append(a))

        # act(os.name を変えている間は Path を作れないので、呼び出しの間だけ差し替える)
        with monkeypatch.context() as m:
            m.setattr(ctypes, "windll", NS(kernel32=kernel), raising=False)
            m.setattr(asr.os, "name", "nt")
            target()

        # assert
        assert seen == [("handle", 0x4000)]


class TestGeminiAllowed:
    @pytest.fixture
    def target(self, monkeypatch):
        from asr import gemini_allowed

        monkeypatch.setattr(sys, "path", list(sys.path))
        return gemini_allowed

    @pytest.mark.parametrize(
        ("genre", "external_api", "key", "expected"),
        [
            ("meeting", "allow", "key", True),
            ("wedding", "allow", "key", False),
            ("meeting", "ask", "key", False),
            ("meeting", "allow", None, False),
        ],
    )
    def test_requires_permission_and_key(
        self, target, root, monkeypatch, genre, external_api, key, expected
    ):
        # arrange
        (root / "digesta.md").write_text(
            f"---\ngenre: {genre}\nexternal_api: {external_api}\n---\n", encoding="utf-8"
        )
        monkeypatch.setattr("digestlib.narration.gemini_key_source", lambda: (key, "出どころ"))

        # act
        actual = target(root)

        # assert
        assert actual is expected


class TestGeminiTranscribe:
    @pytest.fixture
    def target(self):
        from asr import gemini_transcribe

        return gemini_transcribe

    def test_sends_all_audio_in_one_request(self, target, root, monkeypatch):
        # arrange
        (root / "digesta.md").write_text(
            "---\nexternal_api: allow\ngemini_asr_model: test-model\n---\n", encoding="utf-8"
        )
        wav = root / "opening.wav"
        wav.write_bytes(b"RIFFdata")
        seen = {}

        def fake(url, body, what, timeout, hint=""):
            seen.update(url=url, parts=body["contents"][0]["parts"])
            texts = ['{"opening": ', '"こんにちは"}']
            return {"candidates": [{"content": {"parts": [{"text": t} for t in texts]}}]}

        monkeypatch.setattr("digestlib.narration.gemini_post", fake)

        # act
        actual = target(root, {"opening": wav})

        # assert
        assert (actual, seen["url"], seen["parts"][1:]) == (
            {"opening": "こんにちは"},
            "https://generativelanguage.googleapis.com/v1beta/models/test-model:generateContent",
            [
                {"text": "名前: opening"},
                {
                    "inline_data": {
                        "mime_type": "audio/wav",
                        "data": base64.b64encode(b"RIFFdata").decode(),
                    }
                },
            ],
        )


TEAMS_MD = """\
ただの行
**![](media/a.png){width="0.3in"}田中 太郎** 0:05\\
こんにちは。\\
よろしく。
**鈴木** 0:10

**佐藤** 1:02:03
進めます。
"""


class TestCaptions:
    @pytest.fixture
    def target(self):
        from asr import captions

        return captions

    def test_reads_utterances_of_caption_file(self, target, root):
        # arrange
        (root / "rec.vtt").write_text(
            "WEBVTT\r\n\r\n"
            "00:00:01.500 --> 00:00:03.000\n<v 田中>こんにちは</v>\n\n"
            "2\n00:01:05,250 --> 01:00:07,000\n佐藤: 進めます\n次へ\n\n"
            "00:00:09.000 --> 00:00:10.000\n<i></i>\n\n"
            "00:10.000 --> 00:12.000\nはい\n",
            encoding="utf-8",
        )

        # act
        actual = target(root)

        # assert
        assert actual == [
            [1.5, 3.0, "田中", "こんにちは"],
            [10.0, 12.0, "", "はい"],
            [65.25, 3607.0, "佐藤", "進めます 次へ"],
        ]

    def test_uses_teams_transcript_without_caption_file(self, target, root, work):
        # arrange
        (work / "transcript_teams.md").write_text("**佐藤** 0:07\n進めます。\n", encoding="utf-8")

        # act
        actual = target(root)

        # assert
        assert actual == [[7.0, 37.0, "佐藤", "進めます。"]]


class TestTeamsDocx:
    @pytest.fixture
    def target(self):
        from asr import teams_docx

        return teams_docx

    def test_ends_utterance_at_start_of_next(self, target, root, work):
        # arrange
        (work / "transcript_teams.md").write_text(TEAMS_MD, encoding="utf-8")

        # act
        actual = target(root)

        # assert
        assert actual == [
            [5.0, 3723.0, "田中 太郎", "こんにちは。 よろしく。"],
            [3723.0, 3753.0, "佐藤", "進めます。"],
        ]

    def test_returns_none_without_utterance(self, target, root):
        # act
        actual = target(root)

        # assert
        assert actual is None


class TestJoined:
    @pytest.fixture
    def target(self):
        from asr import joined

        return joined

    def test_returns_nothing_for_no_pieces(self, target):
        # act
        actual = target([])

        # assert
        assert actual == []

    def test_maps_words_back_to_original_time(self, target, monkeypatch):
        # arrange
        seen = {}

        def fake(samples, **kw):
            seen.update(length=len(samples), prompt=kw["initial_prompt"])
            return [seg(0.2, 3.5, "あうい", [(0.2, 0.6, "あ"), (1.8, 2.0, "う"), (3.0, 3.5, "い")])]

        monkeypatch.setattr("asr.transcribe", fake)
        pieces = [
            (100.0, np.zeros(16000, dtype=np.float32)),
            (200.0, np.zeros(32000, dtype=np.float32)),
        ]

        # act
        actual = target(pieces, initial_prompt="用語")

        # assert
        assert (actual, seen) == (
            [(100.2, 100.6, "あ"), (200.5, 201.0, "い")],
            {"length": 96000, "prompt": "用語"},
        )


class TestGlossaryTerms:
    @pytest.fixture
    def target(self):
        from asr import glossary_terms

        return glossary_terms

    def test_puts_local_and_misheard_terms_last(self, target, root):
        # arrange
        (root.parent / "digesta.md").write_text(
            "# 設定\n- 無関係\n## 用語集\n<!-- - コメント -->\n  - 聞き違い: 語の前\n"
            "- Alpha\n  - 聞き違い: あるふぁ\n- Beta\n  - 読み: べーた\n- Gamma\n## ほか\n- 対象外\n",
            encoding="utf-8",
        )
        (root / "digesta.md").write_text(
            "## 用語集\n- Gamma\n- Delta\n  - 聞き違い： でるた\n", encoding="utf-8"
        )

        # act
        actual = target(root)

        # assert
        assert actual == ["Beta", "Alpha", "Gamma", "Delta"]

    def test_returns_nothing_without_glossary_file(self, target, root):
        # act
        actual = target(root)

        # assert
        assert actual == []


class TestPromptOf:
    @pytest.fixture
    def target(self):
        from asr import prompt_of

        return prompt_of

    def test_puts_glossary_before_own_prompt(self, target, root):
        # arrange
        (root / "digest/rules.md").write_text("---\nasr_prompt: Alpha\n---\n", encoding="utf-8")
        (root / "digesta.md").write_text("## 用語集\n- Alpha\n- Beta\n", encoding="utf-8")

        # act
        actual = target(root)

        # assert
        assert actual == "Beta。Alpha"

    def test_returns_none_without_hint(self, target, root):
        # act
        actual = target(root)

        # assert
        assert actual is None


class TestShow:
    @pytest.fixture
    def target(self):
        from asr import show

        return show

    def test_prints_sentences_in_range(self, target, work, capsys):
        # arrange
        (work / "win").mkdir()
        (work / "win/205.json").write_text(
            json.dumps(
                [
                    {"start": 210.0, "end": 215.0, "who": "佐藤", "text": "範囲の外"},
                    {"start": 255.0, "end": 260.0, "who": "田中", "text": "はい"},
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (work / "win/300.json").write_text(
            json.dumps([{"start": 300.0, "end": 301.5, "text": "どうも"}], ensure_ascii=False),
            encoding="utf-8",
        )

        # act
        target(work, ["205", "250-270", "300"])

        # assert
        assert capsys.readouterr().out == (
            "=== 205 (250-270)\n  255.00-  260.00 田中: はい\n=== 300\n  300.00-  301.50 どうも\n"
        )


class TestNorm:
    @pytest.fixture
    def target(self):
        from asr import norm

        return norm

    def test_keeps_only_letters_in_normal_width(self, target):
        # act
        actual = target("ＰｙＣｏｎ、 ２０２６ の話!")

        # assert
        assert actual == "PyCon2026の話"


class TestPlain:
    @pytest.fixture
    def target(self):
        from asr import plain

        return plain

    def test_transcribes_audio_file_in_japanese(self, target, monkeypatch):
        # arrange
        monkeypatch.setattr("asr.audio", lambda wav: f"samples of {wav}")
        monkeypatch.setattr("asr.transcribe", lambda samples, **kw: (samples, kw))

        # act
        actual = target("a.wav")

        # assert
        assert actual == (
            "samples of a.wav",
            {"language": "ja", "vad_filter": True, "condition_on_previous_text": False},
        )


class TestCutEdges:
    @pytest.fixture
    def target(self):
        from asr import cut_edges

        return cut_edges

    @pytest.fixture
    def recording(self, work):
        """12 秒の元音声。2.5〜2.6、3.4〜3.5、5.9〜6.1、9〜12 秒が無音で、ほかは同じ大きさで鳴っている"""
        x = np.full(12 * 16000, 16384, dtype=np.int16)
        for a, b in ((2.5, 2.6), (3.4, 3.5), (5.9, 6.1), (9.0, 12.0)):
            x[int(a * 16000) : int(b * 16000)] = 0
        with wave.open(str(work / "audio16k.wav"), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(16000)
            f.writeframes(x.tobytes())

    def test_reports_edges_cut_while_sounding(self, target, work, recording, capsys):
        # arrange
        cuts = [
            {
                "chapter": 1,
                "topics": [
                    {
                        "clips": [
                            {
                                "start": 3.0,
                                "end": 6.0,
                                "subs": [[3.0, 4.0, "最初の\\N字幕"], [5.0, 6.0, "最後"]],
                            }
                        ]
                    },
                    {"title": "スライド"},
                    {"clips": [{"start": 1.0, "end": 2.0, "fx": {"speed": 2}}]},
                    {"clips": [{"start": 7.0, "end": 8.0}]},
                ],
            },
            {"chapter": 2},
        ]

        # act
        target(work, {"t10": 12.5}, cuts)

        # assert
        assert capsys.readouterr().out == (
            "クリップの切れ目 4 か所を元の録画の音量で調べた(文字起こしはしない)。音の途中で切れている疑い 3 か所\n"
            "  動画   12.50 [t10] クリップの頭(3.00 秒)で音が途切れている(+0 dB)。近くの無音: 2.58 / 3.42 / 字幕「最初の 字幕」\n"
            "  動画 - [t13] クリップの頭(7.00 秒)で音が途切れている(+0 dB)。近くの無音: 6.08\n"
            "  動画 - [t13] クリップの終わり(8.00 秒)で音が途切れている(+0 dB)。近くの無音: \n"
            "疑いの多くは耳では問題ない(切れ目にフェードが掛かるので、音の途中で切ってもなじむ)。耳で確かめ、気になる箇所だけ近くの無音(前 / 後)に start / end を移す。語を足すなら外側、前の人の言いかけを落とすなら内側\n"
        )

    def test_passes_edges_in_silence(self, target, work, recording, capsys):
        # arrange
        cuts = [{"chapter": 1, "topics": [{"clips": [{"start": 6.0, "end": 10.0}]}]}]

        # act
        target(work, {}, cuts)

        # assert
        assert capsys.readouterr().out == (
            "クリップの切れ目 2 か所を元の録画の音量で調べた(文字起こしはしない)。音の途中で切れている疑い 0 か所\n\n"
        )


class TestKanaMorae:
    @pytest.fixture
    def target(self):
        from asr import kana_morae

        return kana_morae

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("きょう", [("o", False), ("u", False)]),
            ("漢字", [("a", False), ("N", False), ("i", False)]),
            ("B4", [("i", True), ("i", False), ("o", False), ("N", False)]),
            ("ーっ", [("e", False), ("N", False)]),
            ("ゃま、", [("a", False), ("a", True)]),
        ],
    )
    def test_splits_word_into_vowels(self, target, text, expected):
        # act
        actual = target(text, "e")

        # assert
        assert actual == expected

    def test_creates_converter_only_once(self, target, monkeypatch):
        # arrange
        import asr

        monkeypatch.setattr(asr, "_KKS", None)

        # act
        target("あ")
        first = asr._KKS
        target("い")

        # assert
        assert first is not None and asr._KKS is first


class TestAudioPeaks:
    @pytest.fixture
    def target(self, monkeypatch):
        from asr import audio_peaks

        monkeypatch.setitem(sys.modules, "faster_whisper", types.ModuleType("faster_whisper"))
        monkeypatch.setitem(
            sys.modules,
            "faster_whisper.vad",
            NS(get_speech_timestamps=lambda chunk: [{"start": 0, "end": 8000}]),
        )
        return audio_peaks

    @pytest.fixture
    def ffmpeg(self, monkeypatch):
        """ebur128 の記録を stderr に出す ffmpeg の代わり。0.1 秒ごとの音量(M)を渡す"""

        def fake(levels):
            log = "".join(
                f"[Parsed_ebur128_0 @ 0x1] t: {(i + 1) / 10:<10g} TARGET:-23 LUFS    M: {v:5.1f} S:-120.7\n"
                for i, v in enumerate(levels)
            )
            monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: NS(stderr=log))

        return fake

    def test_yields_nothing_without_loudness_log(self, target, ffmpeg):
        # arrange
        ffmpeg([])

        # act
        actual = list(target(Path("rec.mp4")))

        # assert
        assert actual == []

    def test_yields_local_peaks_louder_than_surroundings(self, target, ffmpeg, monkeypatch):
        # arrange
        levels = [-40.0] * 20
        levels[2], levels[8], levels[16], levels[19] = -20.0, -31.0, -37.0, -60.0
        ffmpeg(levels)
        monkeypatch.setattr("asr.audio", lambda video: np.zeros(32000, dtype=np.float32))

        # act
        actual = list(target(Path("rec.mp4")))

        # assert
        assert actual == [(0.3, ["loud"], 1.0), (0.9, ["loud", "nospeech"], 0.5)]


class TestVisualPeaks:
    @pytest.fixture
    def target(self):
        from asr import visual_peaks

        return visual_peaks

    def test_yields_cuts_and_continued_motion(self, target, monkeypatch):
        # arrange
        scores = [(0, 0.4), (0.5, 0.1), (1, 0.01), (1.5, 0.25), (2, 0.25)]
        log = "".join(
            f"frame:{i}    pts:{i}     pts_time:{t}\nlavfi.scene_score={v:.6f}\n"
            for i, (t, v) in enumerate(scores)
        )
        monkeypatch.setattr(subprocess, "check_output", lambda cmd, text: log)

        # act
        actual = list(target(Path("rec.mp4")))

        # assert
        assert actual == [(0.0, ["cut"], 0.4), (0.5, ["motion"], 0.5), (2.0, ["motion"], 1)]


class TestMomentRows:
    @pytest.fixture
    def target(self):
        from asr import moment_rows

        return moment_rows

    def test_groups_events_within_ten_seconds(self, target):
        # arrange
        events = [
            (-1, ["words"], 1),
            (10, ["loud"], 0.5),
            (15, ["words"], 1),
            (18, ["cut"], 0.4),
            (60, ["loud", "nospeech"], 1.0),
            (200, ["cut"], 1.0),
        ]
        caps = [(12, 14, "", "決定です"), (19, 21, "", "次回"), (40, 42, "", "別の話")]

        # act
        actual = list(target(events, caps, 62, (0.3, 0.1, 0.5, 0.1)))

        # assert
        assert actual == [
            {
                "t": 15,
                "span": [10, 20],
                "kind": ["cut", "loud", "words"],
                "score": 0.75,
                "text": "決定です 次回",
            },
            {"t": 60, "span": [55, 62], "kind": ["loud", "nospeech"], "score": 0.4},
        ]


class TestMomentSheet:
    @pytest.fixture
    def target(self):
        from asr import moment_sheet

        return moment_sheet

    def test_draws_placeholder_without_moments(self, target, tmp_path):
        # arrange
        from PIL import Image

        path = tmp_path / "moments.jpg"

        # act
        target(Path("rec.mp4"), path, [], 10)

        # assert
        assert Image.open(path).size == (960, 180)

    def test_pastes_frames_of_each_moment(self, target, tmp_path, monkeypatch):
        # arrange
        from io import BytesIO

        from PIL import Image

        png = BytesIO()
        Image.new("RGB", (320, 180), "red").save(png, "PNG")
        frames = {"0": png.getvalue(), "4": png.getvalue()}  # 5、9.9、8.9 秒にはフレームがない
        seeks = []

        def fake(cmd):
            seeks.append(cmd[4])
            return frames.get(cmd[4], b"")

        monkeypatch.setattr(subprocess, "check_output", fake)
        path = tmp_path / "moments.jpg"

        # act
        target(Path("rec.mp4"), path, [{"t": 5, "span": [0, 10]}], 10)

        # assert
        sheet = Image.open(path)
        assert (
            sheet.size,
            seeks,
            [sheet.getpixel((x, 100))[0] > 200 for x in (160, 480, 800)],
        ) == ((960, 180), ["0", "5", "4", "9.9", "8.9"], [True, True, False])


class TestMoments:
    @pytest.fixture
    def target(self, monkeypatch):
        import asr

        self.sheet = {}

        def sheet(video, path, top, duration):
            path.write_bytes(b"jpg")
            self.sheet.update(video=video.name, top=top, duration=duration)

        monkeypatch.setattr(asr, "moment_sheet", sheet)
        monkeypatch.setattr(asr, "audio_peaks", lambda video: iter([(30.0, ["loud"], 1.0)]))
        monkeypatch.setattr(asr, "visual_peaks", lambda video: iter([(70.0, ["cut"], 0.5)]))
        return asr.moments

    @pytest.fixture
    def ffprobe(self, root, monkeypatch):
        """ffprobe の代わり。録画は 120 秒で、streams に渡した種類のストリームを持つ"""
        (root / "rec.mp4").write_bytes(b"")

        def fake(streams):
            monkeypatch.setattr(
                subprocess,
                "check_output",
                lambda cmd, **kw: "120.0" if "format=duration" in cmd else streams,
            )

        return fake

    def test_ranks_moments_of_sound_captions_and_picture(self, target, root, work, ffprobe, capsys):
        # arrange
        ffprobe("video\naudio\n")
        (root / "rec.vtt").write_text(
            "WEBVTT\n\n00:00:10.000 --> 00:00:12.000\nありがとうございました\n\n"
            "00:00:50.000 --> 00:00:52.000\nふつうの話\n",
            encoding="utf-8",
        )

        # act
        target(root, ["--top", "1", "--visual"])

        # assert
        first = {
            "t": 10.0,
            "span": [5.0, 15.0],
            "kind": ["words"],
            "score": 0.5,
            "text": "ありがとうございました",
        }
        assert (
            yaml.safe_load((work / "moments.yaml").read_text(encoding="utf-8")),
            self.sheet,
            capsys.readouterr().out,
        ) == (
            [
                first,
                {"t": 30.0, "span": [25.0, 35.0], "kind": ["loud"], "score": 0.3},
                {"t": 70.0, "span": [65.0, 75.0], "kind": ["cut"], "score": 0.1},
            ],
            {"video": "rec.mp4", "top": [first], "duration": 120.0},
            "3 件 0:10.00 0:30.00 1:10.00\n",
        )

    def test_uses_own_transcript_without_captions(self, target, root, work, ffprobe, capsys):
        # arrange
        ffprobe("video\n")
        (work / "transcript_asr.md").write_text(
            "[00:01:05] (拍手)\n\n[00:02:00] ふつうの話\n\n", encoding="utf-8"
        )

        # act
        target(root, [])

        # assert
        assert (
            yaml.safe_load((work / "moments.yaml").read_text(encoding="utf-8")),
            capsys.readouterr().out,
        ) == (
            [{"t": 65, "span": [60, 70], "kind": ["words"], "score": 0.5, "text": "(拍手)"}],
            "1 件 1:05.00\n",
        )

    def test_exits_for_recording_without_picture(self, target, root, ffprobe):
        # arrange
        ffprobe("audio\n")

        # act
        with pytest.raises(SystemExit) as e:
            target(root, [])

        # assert
        assert str(e.value) == "moments には映像のある録画が必要"

    def test_rejects_top_out_of_range(self, target, root, capsys):
        # act
        with pytest.raises(SystemExit):
            target(root, ["--top", "364"])

        # assert
        assert "--top は1〜363" in capsys.readouterr().err


NARRATION = """\
<!-- 下書きのメモ
## draft
-->
## opening  最初のカード
こんにちは、
みなさん。

## 読み
- 漢字: かんじ

## outro
ありがとう。
"""

TIMELINE = """\
  0:00.00  opening (5.00s)
  0:05.00  t10 (20.00s)
  0:25.00  t11 (5.50s)
  0:30.50  t12 (4.00s)
  0:34.50  outro (2.00s)
"""

CUTS = """\
- chapter: 1
  topics:
    - title: 録画が 2 本
      clips:
        - {start: 100, end: 112}
        - {start: 200, end: 208}
    - title: 早送りと等倍
      clips:
        - {start: 300, end: 303, fx: {speed: 2}}
        - {start: 310, end: 314}
    - title: スライド
    - title: timeline.txt にない話題
      clips:
        - {start: 400, end: 404}
- chapter: 2
"""

ASS = """\
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 1,0:00:00.00,0:00:03.00,Full,Topic,0,0,0,,{\\an7\\pos(60,48)}1章  /  話題の名前です
Dialogue: 0,0:00:00.20,0:00:02.50,Sub,,0,0,0,,{\\an2}Q. 今日は進捗の(補足)\\N報告をします
Dialogue: 0,0:00:05.00,0:00:07.00,Sub,,0,0,0,,途中の字幕は対象外です
Dialogue: 0,0:00:09.50,0:00:11.90,Sub,,0,0,0,,これで終わりにします
Dialogue: 0,0:00:12.10,0:00:13.00,Sub,,0,0,0,,はい
"""

CHECKED = (
    "クリップの境目に掛かる字幕 2 本を照合(ナレーションは check-narration で見る)。欠けの疑い {} 本"
    "(漢字の表記違いによる誤検出もある。疑いの箇所だけ耳か show で確かめる)\n"
)


class TestMain:
    @pytest.fixture
    def target(self, monkeypatch):
        import asr

        monkeypatch.setattr(asr, "ASR_CACHE", None)

        def call(*argv):
            monkeypatch.setattr(sys, "argv", ["asr.py", *map(str, argv)])
            asr.main()

        return call

    @pytest.fixture
    def whisper(self, monkeypatch):
        """audio と model の代わり。音声の秒数と、聞き取る Segment を渡す"""

        def fake(seconds, segs):
            model = FakeWhisper(segs)
            monkeypatch.setattr(
                "asr.audio", lambda path: np.zeros(seconds * 16000, dtype=np.float32)
            )
            monkeypatch.setattr("asr.model", lambda: model)
            return model

        return fake

    @pytest.fixture
    def win(self, work):
        """保存済みの区間(digest/work/win/<開始秒>.json)を書く"""
        (work / "win").mkdir()

        def write(start, rows):
            (work / f"win/{start}.json").write_text(
                json.dumps(rows, ensure_ascii=False), encoding="utf-8"
            )

        return write

    @pytest.fixture
    def digest(self, root, work):
        """動画を作り終えた会議(timeline.txt、cuts.yaml、t10 の字幕)"""
        (work / "timeline.txt").write_text(TIMELINE, encoding="utf-8")
        (root / "digest/cuts.yaml").write_text(CUTS, encoding="utf-8")
        (work / "seg").mkdir()
        (work / "seg/t10.ass").write_text(ASS, encoding="utf-8")

    @pytest.mark.parametrize("argv", [[], ["unknown", "."]])
    def test_exits_with_usage(self, target, argv):
        # act
        with pytest.raises(SystemExit) as e:
            target(*argv)

        # assert
        assert str(e.value).startswith("文字起こし(ローカルの faster-whisper)。")

    def test_moments_passes_options(self, target, root, work, monkeypatch):
        # arrange
        import asr

        seen = []
        monkeypatch.setattr(asr, "moments", lambda *a: seen.append(a))

        # act
        target("moments", root, "--top", "5")

        # assert
        assert (seen, asr.ASR_CACHE) == ([(root, ["--top", "5"])], work / "asr_cache")

    def test_full_writes_whole_transcript(self, target, root, work, whisper, capsys):
        # arrange
        (work / "transcript_asr.md").write_text("[00:00:05] 前の結果\n\n", encoding="utf-8")
        (work / "transcript_asr.done").write_text("", encoding="utf-8")
        model = whisper(5, [seg(1.2, 2.0, " こんにちは "), seg(3661.9, 3663.0, "以上です")])

        # act
        target("full", root, "--force")

        # assert
        assert (
            (work / "transcript_asr.md").read_text(encoding="utf-8"),
            (work / "transcript_asr.done").exists(),
            model.calls[0][0],
            capsys.readouterr().out,
        ) == (
            "[00:00:01] こんにちは\n\n[01:01:01] 以上です\n\n",
            True,
            80000,
            f"{work / 'transcript_asr.md'} (話者の区別はない)\n",
        )

    def test_full_resumes_from_last_sentence(self, target, root, work, whisper, capsys):
        # arrange
        (work / "transcript_asr.md").write_text(
            "[00:00:05] 一つ目\n\n[00:01:10] 途中まで\n\n", encoding="utf-8"
        )
        model = whisper(80, [seg(2.4, 3.0, "続きです")])

        # act
        target("full", root)

        # assert
        assert (
            (work / "transcript_asr.md").read_text(encoding="utf-8"),
            model.calls[0][0],
            capsys.readouterr().out.splitlines()[0],
        ) == (
            "[00:00:05] 一つ目\n\n[00:01:12] 続きです\n\n",
            160000,
            "続きから起こす: 1分10秒から(やり直すなら --force)",
        )

    def test_full_starts_over_when_last_sentence_has_no_time(self, target, root, work, whisper):
        # arrange
        (work / "transcript_asr.md").write_text("時刻のないメモ\n\n", encoding="utf-8")
        whisper(5, [seg(1.0, 2.0, "はい")])

        # act
        target("full", root)

        # assert
        assert (work / "transcript_asr.md").read_text(encoding="utf-8") == "[00:00:01] はい\n\n"

    def test_full_exits_when_already_done(self, target, root, work):
        # arrange
        (work / "transcript_asr.done").write_text("", encoding="utf-8")

        # act
        with pytest.raises(SystemExit) as e:
            target("full", root)

        # assert
        assert str(e.value) == (
            f"{work / 'transcript_asr.md'} は全編の文字起こしが済んでいる(やり直すなら --force)"
        )

    @pytest.fixture
    def captioned(self, root):
        (root / "rec.vtt").write_text(
            "WEBVTT\n\n00:00:05.000 --> 00:00:08.000\n範囲の外\n\n"
            "00:00:12.000 --> 00:00:14.000\n<v 田中>こんにちは</v>\n\n"
            "00:00:15.000 --> 00:00:16.500\nはい\n",
            encoding="utf-8",
        )

    def test_windows_uses_time_of_captions(self, target, root, work, captioned, capsys):
        # act
        target("windows", root, "10-20")

        # assert
        assert (
            json.loads((work / "win/10.json").read_text(encoding="utf-8")),
            (work / "win/10-20.txt").read_text(encoding="utf-8"),
            capsys.readouterr().out.splitlines()[1],
        ) == (
            [
                {"start": 12.0, "end": 14.0, "who": "田中", "text": "こんにちは", "words": []},
                {"start": 15.0, "end": 16.5, "who": "", "text": "はい", "words": []},
            ],
            "   12.00-   14.00 田中: こんにちは\n   15.00-   16.50 はい\n",
            f"10-20: 2 文 → {work / 'win/10-20.txt'}",
        )

    def test_windows_prints_sentences_of_captions(self, target, root, captioned, capsys):
        # act
        target("windows", root, "10-20", "--print")

        # assert
        assert capsys.readouterr().out.splitlines()[1:] == [
            "=== 10",
            "   12.00-   14.00 田中: こんにちは",
            "   15.00-   16.50 はい",
        ]

    @pytest.fixture
    def listened(self, monkeypatch):
        """区間を切り出す ffmpeg と、その聞き取りの代わり。呼ばれた内容を返す"""
        seen = {}

        def ffmpeg(cmd, check):
            Path(cmd[-1]).write_bytes(b"RIFF")
            seen["cut"] = cmd[3:7]

        def transcribe(samples, **kw):
            seen["prompt"] = kw["initial_prompt"]
            return [seg(0.5, 2.0, " こんにちは ", [(0.5, 1.0, "こん"), (1.0, 2.0, "にちは")])]

        monkeypatch.setattr(subprocess, "run", ffmpeg)
        monkeypatch.setattr("asr.audio", lambda wav: np.zeros(16000, dtype=np.float32))
        monkeypatch.setattr("asr.transcribe", transcribe)
        return seen

    def test_windows_transcribes_without_captions(self, target, root, work, listened, capsys):
        # arrange
        (root / "digesta.md").write_text("---\nasr_prompt: 固有名詞\n---\n", encoding="utf-8")

        # act
        target("windows", root, "10-20")

        # assert
        assert (
            json.loads((work / "win/10.json").read_text(encoding="utf-8")),
            sorted(p.name for p in (work / "win").iterdir()),
            (work / "win/10-20.txt").read_text(encoding="utf-8"),
            listened,
            capsys.readouterr().out,
        ) == (
            [
                {
                    "start": 10.5,
                    "end": 12.0,
                    "text": "こんにちは",
                    "words": [[10.5, 11.0, "こん"], [11.0, 12.0, "にちは"]],
                }
            ],
            ["10-20.txt", "10.json"],
            "   10.50-   12.00 こんにちは\n",
            {"cut": ["-ss", "10", "-t", "10"], "prompt": "固有名詞"},
            f"10-20: 1 文 → {work / 'win/10-20.txt'}(find <語> で探す、show 10 <a-b> で範囲を読む)\n",
        )

    def test_windows_transcribes_again_on_request(self, target, root, captioned, listened, capsys):
        # act
        target("windows", root, "10-20", "--asr", "--print")

        # assert
        assert capsys.readouterr().out == "=== 10\n   10.50-   12.00 こんにちは\n"

    def test_visemes_writes_vowels_of_new_audio(self, target, root, work, monkeypatch, capsys):
        # arrange
        (work / "narr").mkdir()
        (work / "narr/a.wav").write_bytes(b"old")
        key = hashlib.sha256(b"old").hexdigest()[:20] + ":2"
        (work / "narr/a.vis.json").write_text(json.dumps({"key": key}), encoding="utf-8")
        (work / "narr/b.wav").write_bytes(b"new")
        monkeypatch.setattr("asr.audio", lambda wav: np.zeros(16000, dtype=np.float32))
        words = [(0.0, 1.0, "かお"), (1.0, 1.2, "、"), (1.2, 2.0, "ーま")]
        monkeypatch.setattr("asr.transcribe", lambda samples, **kw: [seg(0.0, 2.0, "", words)])

        # act
        target("visemes", root)

        # assert
        assert (
            json.loads((work / "narr/a.vis.json").read_text(encoding="utf-8")),
            json.loads((work / "narr/b.vis.json").read_text(encoding="utf-8")),
            capsys.readouterr().out,
        ) == (
            {"key": key},
            {
                "key": hashlib.sha256(b"new").hexdigest()[:20] + ":2",
                "morae": [
                    [0.0, 0.5, "a", False],
                    [0.5, 1.0, "o", False],
                    [1.2, 1.6, "o", False],
                    [1.6, 2.0, "a", True],
                ],
            },
            "口の形(拍ごとの母音): 今回作成 b\n",
        )

    def test_show_prints_saved_window(self, target, root, win, capsys):
        # arrange
        win(5, [{"start": 5.0, "end": 6.0, "text": "はい"}])

        # act
        target("show", root, "5", "--print")

        # assert
        assert capsys.readouterr().out == "=== 5\n    5.00-    6.00 はい\n"

    def test_find_prints_sentences_with_word(self, target, root, win, capsys):
        # arrange
        win(100, [{"start": 100.0, "end": 101.0, "text": "締めです"}])
        win(
            5,
            [
                {"start": 5.0, "end": 6.0, "who": "田中", "text": "Py Con の話"},
                {"start": 7.0, "end": 8.0, "text": "別の話"},
            ],
        )

        # act
        target("find", root, "PyCon", "締め", "--print")

        # assert
        assert capsys.readouterr().out == (
            "    5.00-    6.00 田中: Py Con の話\n"
            "  100.00-  101.00 締めです\n"
            "2 件(区間 5, 100 から)\n"
        )

    def test_words_prints_time_of_each_word(self, target, root, win, capsys):
        # arrange
        words = [[5.0, 5.5, "あ"], [6.0, 6.4, "い"], [9.0, 9.5, "う"]]
        win(5, [{"start": 5.0, "end": 9.5, "text": "あいう", "words": words}])

        # act
        target("words", root, "5", "5", "8")

        # assert
        assert capsys.readouterr().out == "5.00|あ 6.00|い\n"

    def test_words_exits_for_window_made_from_captions(self, target, root, win):
        # arrange
        win(5, [{"start": 5.0, "end": 9.5, "text": "あいう", "words": []}])

        # act
        with pytest.raises(SystemExit) as e:
            target("words", root, "5", "5", "8")

        # assert
        assert str(e.value) == (
            "区間 5 には単語の時刻がない(vtt / srt / docx から作った区間)。"
            "windows <dir> <区間> --asr で起こし直す"
        )

    @pytest.fixture
    def narrated(self, root, work):
        """原稿と、opening だけのナレーション音声"""
        (root / "digest/narration.md").write_text(NARRATION, encoding="utf-8")
        (work / "narr").mkdir()
        (work / "narr/opening.wav").write_bytes(b"RIFF")

    def test_check_narration_listens_with_gemini(
        self, target, root, work, narrated, monkeypatch, capsys
    ):
        # arrange
        seen = []

        def fake(root, wavs):
            seen.append(wavs)
            return {"opening": "こんにちわ"}

        monkeypatch.setattr("asr.gemini_allowed", lambda root: True)
        monkeypatch.setattr("asr.gemini_transcribe", fake)

        # act
        target("check-narration", root)

        # assert
        assert (seen, capsys.readouterr().out) == (
            [{"opening": work / "narr/opening.wav"}],
            (
                "opening\n  原稿: こんにちは、 みなさん。\n  聞取: こんにちわ\n"
                "outro\n  原稿: ありがとう。\n  聞取: (音声なし)\n"
                "聞き取りは Gemini。漢字や英字の表記が原稿と違って当然。読み(音)が違う箇所だけを問題にする\n"
            ),
        )

    def test_check_narration_listens_locally(self, target, root, narrated, monkeypatch, capsys):
        # arrange
        monkeypatch.setattr("asr.plain", lambda wav: [NS(text="こんにちは"), NS(text="皆さん")])

        # act
        target("check-narration", root, "--local")

        # assert
        assert capsys.readouterr().out == (
            "opening\n  原稿: こんにちは、 みなさん。\n  聞取: こんにちは皆さん\n"
            "outro: 音声なし\n"
            "聞き取りは漢字や英字の表記が原稿と違って当然。読み(音)が違う箇所だけを問題にする\n"
        )

    def test_check_video_checks_volume_at_edges(self, target, root, work, monkeypatch):
        # arrange
        (root / "digest/cuts.yaml").write_text(CUTS, encoding="utf-8")
        seen = []
        monkeypatch.setattr("asr.cut_edges", lambda *a: seen.append(a))

        # act
        target("check-video", root)

        # assert
        assert seen == [(work, {}, yaml.safe_load(CUTS))]

    def test_check_video_needs_movie_to_listen(self, target, root):
        # arrange
        (root / "digest/cuts.yaml").write_text(CUTS, encoding="utf-8")

        # act
        with pytest.raises(SystemExit) as e:
            target("check-video", root, "--asr")

        # assert
        assert str(e.value) == (
            "--asr は完成動画を聞くので、先に動画を作る(digest/work/timeline.txt がない)"
        )

    def test_check_video_stops_without_clips(self, target, root, work, capsys):
        # arrange
        (work / "timeline.txt").write_text(TIMELINE, encoding="utf-8")
        (root / "digest/cuts.yaml").write_text("", encoding="utf-8")

        # act
        target("check-video", root, "--asr")

        # assert
        assert capsys.readouterr().out == "音声を検査する clip がない\n"

    def test_check_video_reports_subtitles_not_heard(
        self, target, root, work, digest, monkeypatch, capsys
    ):
        # arrange
        pieces = []

        def fake(given):
            pieces.extend((a, len(x)) for a, x in given)
            return [(5.1, 6.0, "今日は進捗の報告"), (14.6, 15.5, "これでお")]

        monkeypatch.setattr("asr.audio", lambda path: np.zeros(40 * 16000, dtype=np.float32))
        monkeypatch.setattr("asr.joined", fake)

        # act
        target("check-video", root, "--asr")

        # assert
        assert (
            pieces,
            (work / "digest_asr.txt").read_text(encoding="utf-8"),
            capsys.readouterr().out,
        ) == (
            [(5.0, 64000), (13.0, 192000), (26.5, 64000)],
            "   5.10-   6.00 今日は進捗の報告\n  14.60-  15.50 これでお\n",
            "クリップ 3 本の境目、計 20 秒を文字起こしする\n"
            + CHECKED.format(1)
            + "    14.50-  16.90 [t10] 末尾が聞き取りにない: 字幕「これで終わりにします」/ 聞取「これでお」\n"
            + f"聞き取り: {work / 'digest_asr.txt'}\n",
        )

    def test_check_video_reuses_saved_transcript(self, target, root, work, digest, capsys):
        # arrange
        heard = "   5.10-   6.00 今日は進捗の報告\n  14.60-  16.80 これで終わりにします\n"
        (work / "digest_asr.txt").write_text(heard, encoding="utf-8")

        # act
        target("check-video", root, "--asr", "--reuse", "--print")

        # assert
        assert capsys.readouterr().out == (
            heard + CHECKED.format(0) + "\n" + f"聞き取り: {work / 'digest_asr.txt'}\n"
        )
