import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

GLOSSARY = """\
---
fps: 30
---
<!-- - 消した語 -->
  - 節の外の子

## ルール
- 用語集ではない

## 用語集(人名と用語)
  - 親のない子
- 山田
  - 読み: やまだ
  * 聞き違い：山だ、矢間田
  - 営業部
  - 部長
ただの文
- API

## その他
- 対象外
"""

GENRE = "genre は meeting / ceremony / conference / council / wedding / event のどれか"


@pytest.fixture
def project(tmp_path, monkeypatch):
    """会議のフォルダ(proj/m1)を作る関数。設定は会議の digesta.md に、スタイルは proj/styles/mine に書く"""
    from digestlib import common

    monkeypatch.delenv("DIGESTA_STYLES_PATH", raising=False)
    monkeypatch.setattr(common, "STYLES", tmp_path / "bundled")

    def make(settings=None, style=None):
        root = tmp_path / "proj/m1"
        root.mkdir(parents=True)
        mine = tmp_path / "proj/styles/mine"
        mine.mkdir(parents=True)
        (mine / "style.yaml").write_text(yaml.safe_dump(style or {}), encoding="utf-8")
        cfg = {"style": "mine", "styles_path": "styles", **(settings or {})}
        (root / "digesta.md").write_text(
            "---\n" + yaml.safe_dump(cfg, allow_unicode=True) + "---\n", encoding="utf-8"
        )
        return root

    return make


class TestDie:
    @pytest.fixture
    def target(self):
        from digestlib.common import die

        return die

    def test_exits_with_message(self, target):
        # act
        with pytest.raises(SystemExit) as e:
            target("だめ")

        # assert
        assert str(e.value) == "エラー: だめ"


class TestEnsureLibass:
    @pytest.fixture
    def target(self):
        from digestlib.common import ensure_libass

        return ensure_libass

    @pytest.mark.parametrize(
        ("filters", "expected"),
        [
            (" .. subtitles  V->V\n", "plain"),  # そのまま使う
            (" .. scale  V->V\n", "bundled"),
            (None, "bundled"),  # ffmpeg が入っていない
        ],
    )
    def test_uses_ffmpeg_with_libass(self, target, tmp_path, monkeypatch, filters, expected):
        # arrange
        from digestlib import common

        for name in ("plain", "bundled"):
            (tmp_path / name).mkdir()
            if name == "bundled" or filters is not None:
                (tmp_path / name / "ffmpeg").touch(0o755)
        monkeypatch.setenv("PATH", str(tmp_path / "plain"))
        monkeypatch.setattr(common, "run", lambda cmd: SimpleNamespace(stdout=filters))
        monkeypatch.setattr(common, "FFMPEG_BIN", tmp_path / "bin")
        bundled = SimpleNamespace(get_ffmpeg_exe=lambda: str(tmp_path / "bundled/ffmpeg"))
        monkeypatch.setitem(sys.modules, "imageio_ffmpeg", bundled)

        # act
        target()

        # assert
        actual = shutil.which("ffmpeg")
        assert actual is not None
        assert Path(actual).resolve().parent.name == expected


class TestLocalNarrator:
    @pytest.fixture
    def target(self):
        from digestlib.common import local_narrator

        return local_narrator

    @pytest.mark.parametrize(
        ("source", "voice", "expected"),
        [
            (None, None, None),
            ("x = 1\n", None, None),
            (
                'def narrator(cfg, voice):\n    return cfg["voice"], voice\n',
                "Kore",
                ("Leda", "Kore"),
            ),
        ],
    )
    def test_asks_narrator_of_local_file(self, target, no_local, source, voice, expected):
        # arrange
        if source:
            no_local.write_text(source, encoding="utf-8")

        # act
        actual = target({"voice": "Leda"}, voice)

        # assert
        assert actual == expected


class TestRun:
    @pytest.fixture
    def target(self):
        from digestlib.common import run

        return run

    @pytest.fixture
    def process(self, monkeypatch):
        """subprocess.run の代わり。渡した終了コードで終わり、呼ばれたときの引数を覚える"""
        from digestlib import common

        def fake(returncode):
            calls = []

            def run(cmd, **kw):
                calls.append((cmd, kw["cwd"]))
                return subprocess.CompletedProcess(cmd, returncode, "out", "boom")

            monkeypatch.setattr(common.subprocess, "run", run)
            return calls

        return fake

    def test_runs_command_as_strings(self, target, process, tmp_path):
        # arrange
        calls = process(0)

        # act
        actual = target(["ffmpeg", "-i", tmp_path, 1], cwd=tmp_path)

        # assert
        assert (actual.stdout, calls) == ("out", [(["ffmpeg", "-i", str(tmp_path), "1"], tmp_path)])

    def test_dies_when_command_fails(self, target, process):
        # arrange
        process(1)

        # act
        with pytest.raises(SystemExit) as e:
            target(["ffmpeg", "-i", "a.mp4"])

        # assert
        assert str(e.value) == "エラー: コマンド失敗: ffmpeg -i a.mp4 …\nboom"

    def test_returns_result_when_failure_is_allowed(self, target, process):
        # arrange
        process(1)

        # act
        actual = target(["ffmpeg", "-i", "a.mp4"], check=False)

        # assert
        assert (actual.returncode, actual.stderr) == (1, "boom")


class TestDurOf:
    @pytest.fixture
    def target(self):
        from digestlib.common import dur_of

        return dur_of

    def test_returns_seconds_from_ffprobe(self, target, monkeypatch, tmp_path):
        # arrange
        from digestlib import common

        calls = []
        monkeypatch.setattr(
            common.subprocess, "check_output", lambda cmd: calls.append(cmd) or b"12.5\n"
        )

        # act
        actual = target(tmp_path / "a.wav")

        # assert
        assert (actual, calls[0][0], calls[0][-1]) == (12.5, "ffprobe", str(tmp_path / "a.wav"))


class TestFrameSize:
    @pytest.fixture
    def target(self):
        from digestlib.common import frame_size

        return frame_size

    def test_reads_first_video_stream(self, target, monkeypatch):
        # arrange
        monkeypatch.setattr("subprocess.check_output", lambda cmd: b"1280,720,\n")

        # act
        actual = target("rec.mp4")

        # assert
        assert actual == (1280, 720)


class TestCropFits:
    @pytest.fixture
    def target(self):
        from digestlib.common import crop_fits

        return crop_fits

    @pytest.mark.parametrize(
        ("crop", "expected"),
        [
            pytest.param("640:360:640:360", True, id="右下の端まで"),
            pytest.param("641:360:640:360", False, id="右にはみ出す"),
            pytest.param("640:361:640:360", False, id="下にはみ出す"),
            pytest.param("0:360:0:0", False, id="幅が 0"),
            pytest.param("640:360", False, id="値が足りない"),
            pytest.param(None, False, id="書いていない"),
        ],
    )
    def test_tells_whether_area_is_in_recording(self, target, crop, expected):
        # act
        actual = target(crop, (1280, 720))

        # assert
        assert actual is expected


class TestTs:
    @pytest.fixture
    def target(self):
        from digestlib.common import ts

        return ts

    def test_formats_minutes_and_seconds(self, target):
        # act
        actual = target(75.5)

        # assert
        assert actual == "1:15.50"


class TestAssTs:
    @pytest.fixture
    def target(self):
        from digestlib.common import ass_ts

        return ass_ts

    def test_formats_hours_minutes_and_seconds(self, target):
        # act
        actual = target(3675.25)

        # assert
        assert actual == "1:01:15.25"


class TestAssSec:
    @pytest.fixture
    def target(self):
        from digestlib.common import ass_sec

        return ass_sec

    def test_parses_ass_time(self, target):
        # act
        actual = target("1:01:15.25")

        # assert
        assert actual == 3675.25


class TestCaptionCues:
    @pytest.fixture
    def target(self):
        from digestlib.common import caption_cues

        return caption_cues

    def test_returns_empty_without_file(self, target, tmp_path):
        # act
        actual = target(tmp_path / "none.ass", 10)

        # assert
        assert actual == []

    def test_returns_shifted_cues_without_topic_and_blank(self, target, tmp_path):
        # arrange
        ass = tmp_path / "a.ass"
        ass.write_text(
            "[Events]\n"
            "Dialogue: 1,0:00:00.00,0:00:03.00,Full,Topic,0,0,0,,話題名\n"
            "Dialogue: 0,0:00:01.00,0:00:02.50,Sub,,0,0,0,,{\\pos(960,980)}一行目\\N二行目\\hだ, よ\n"
            "Dialogue: 0,0:00:03.00,0:00:04.00,Sub,,0,0,0,,{\\an5}\n",
            encoding="utf-8",
        )

        # act
        actual = target(ass, 10)

        # assert
        assert actual == [(11.0, 12.5, "一行目\n二行目 だ, よ")]


class TestWriteCaptions:
    @pytest.fixture
    def target(self):
        from digestlib.common import write_captions

        return write_captions

    def test_writes_srt_and_vtt_next_to_movie(self, target, tmp_path):
        # arrange
        movie = tmp_path / "m.mp4"

        # act
        target(movie, [(1.5, 3723.004, "こんにちは")])

        # assert
        expected = (
            "1\n00:00:01,500 --> 01:02:03,004\nこんにちは\n\n",
            "WEBVTT\n\n00:00:01.500 --> 01:02:03.004\nこんにちは\n\n",
        )
        actual = (
            movie.with_suffix(".srt").read_text(encoding="utf-8"),
            movie.with_suffix(".vtt").read_text(encoding="utf-8"),
        )
        assert expected == actual


class TestSha:
    @pytest.fixture
    def target(self):
        from digestlib.common import sha

        return sha

    def test_returns_same_digest_for_same_parts(self, target):
        # act
        actual = target(b"raw", {"b": 1, "a": "あ"})

        # assert
        assert (len(actual), actual) == (20, target(b"raw", {"a": "あ", "b": 1}))

    def test_returns_other_digest_for_other_parts(self, target):
        # act
        actual = target(b"raw", 1)

        # assert
        assert actual != target(b"raw", 2)


class TestFresh:
    @pytest.fixture
    def target(self):
        from digestlib.common import fresh

        return fresh

    @pytest.mark.parametrize(
        ("made", "key", "expected"),
        [(True, "k1", True), (True, "k2", False), (False, "k1", False)],
    )
    def test_tells_if_output_is_made_from_same_key(self, target, tmp_path, made, key, expected):
        # arrange
        out = tmp_path / "a.wav"
        if made:
            out.write_bytes(b"wav")
        (tmp_path / "a.wav.key").write_text("k1", encoding="utf-8")

        # act
        actual = target(out, key)

        # assert
        assert actual is expected

    def test_returns_false_without_key_file(self, target, tmp_path):
        # arrange
        out = tmp_path / "a.wav"
        out.write_bytes(b"wav")

        # act
        actual = target(out, "k1")

        # assert
        assert actual is False


class TestMark:
    @pytest.fixture
    def target(self):
        from digestlib.common import mark

        return mark

    def test_writes_key_next_to_output(self, target, tmp_path):
        # act
        target(tmp_path / "a.wav", "k1")

        # assert
        assert (tmp_path / "a.wav.key").read_text(encoding="utf-8") == "k1"

    def test_creates_empty_output_when_missing(self, target, tmp_path):
        # act
        target(tmp_path / "done", "k1")

        # assert
        assert (tmp_path / "done").read_bytes() == b""

    def test_keeps_existing_output(self, target, tmp_path):
        # arrange
        (tmp_path / "a.wav").write_bytes(b"RIFF")

        # act
        target(tmp_path / "a.wav", "k1")

        # assert
        assert (tmp_path / "a.wav").read_bytes() == b"RIFF"


class TestStyleDirs:
    @pytest.fixture
    def target(self):
        from digestlib.common import style_dirs

        return style_dirs

    @pytest.mark.parametrize(
        ("setting", "env", "expected"),
        [
            ("", "", []),
            (None, "", []),
            ("a: b", "", ["a", "b"]),
            (["a", " b "], "c:a", ["a", "b", "c"]),
        ],
    )
    def test_lists_setting_then_env_then_bundled(
        self, target, tmp_path, monkeypatch, setting, env, expected
    ):
        # arrange
        from digestlib.common import STYLES

        monkeypatch.setattr("os.pathsep", ":")
        monkeypatch.setenv("DIGESTA_STYLES_PATH", env)

        # act
        actual = target(setting, tmp_path)

        # assert
        assert actual == [tmp_path / x for x in expected] + [STYLES]

    def test_leaves_list_of_setting_as_is(self, target, tmp_path, monkeypatch):
        # arrange
        monkeypatch.setenv("DIGESTA_STYLES_PATH", "c")
        setting = ["a"]

        # act
        target(setting, tmp_path)

        # assert
        assert setting == ["a"]


class TestFrontmatter:
    @pytest.fixture
    def target(self):
        from digestlib.common import frontmatter

        return frontmatter

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("---\nfps: 30\nstyle: mono\n---\n# 本文\n", {"fps": 30, "style": "mono"}),
            ("---\n# 設定なし\n---\n", {}),
            ("# 本文だけ\n", {}),
        ],
    )
    def test_returns_yaml_at_head(self, target, tmp_path, text, expected):
        # arrange
        path = tmp_path / "digesta.md"
        path.write_text(text, encoding="utf-8")

        # act
        actual = target(path)

        # assert
        assert actual == expected

    def test_returns_empty_without_file(self, target, tmp_path):
        # act
        actual = target(tmp_path / "digesta.md")

        # assert
        assert actual == {}


class TestGlossaryTerms:
    @pytest.fixture
    def target(self):
        from digestlib.common import glossary_terms

        return glossary_terms

    def test_prefers_term_of_meeting_folder(self, target, tmp_path):
        # arrange
        ep = SimpleNamespace(digesta=tmp_path / "digesta.md", digesta_local=tmp_path / "local.md")
        ep.digesta.write_text("## 用語集\n- 山田\n  - 読み: やまだ\n- API\n", encoding="utf-8")
        ep.digesta_local.write_text("## 用語集\n- 山田\n", encoding="utf-8")

        # act
        actual = target(ep)

        # assert
        expected = {
            "山田": {"表記": "山田", "読み": "", "聞き違い": "", "メモ": ""},
            "API": {"表記": "API", "読み": "", "聞き違い": "", "メモ": ""},
        }
        assert expected == actual


class TestGlossary:
    @pytest.fixture
    def target(self):
        from digestlib.common import glossary

        return glossary

    def test_returns_empty_without_file(self, target, tmp_path):
        # act
        actual = target(tmp_path / "digesta.md")

        # assert
        assert actual == []

    def test_returns_terms_in_glossary_section(self, target, tmp_path):
        # arrange
        path = tmp_path / "digesta.md"
        path.write_text(GLOSSARY, encoding="utf-8")

        # act
        actual = target(path)

        # assert
        expected = [
            {"表記": "山田", "読み": "やまだ", "聞き違い": "山だ、矢間田", "メモ": "営業部 部長"},
            {"表記": "API", "読み": "", "聞き違い": "", "メモ": ""},
        ]
        assert expected == actual


class TestEp:
    @pytest.fixture
    def target(self):
        from digestlib.common import Ep

        return Ep

    def test_dies_when_directory_missing(self, target, tmp_path):
        # act
        with pytest.raises(SystemExit) as e:
            target(tmp_path / "none")

        # assert
        assert str(e.value) == f"エラー: ディレクトリがない: {tmp_path / 'none'}"

    @pytest.mark.parametrize(
        ("settings", "expected"),
        [
            ({"genre": "party"}, GENRE + "(いまは 'party')"),
            ({"genre": ["meeting"]}, GENRE + "(いまは ['meeting'])"),
            ({"file_names": "fr"}, "file_names は en / ja のどれか(いまは 'fr')"),
            ({"narration_speed": 3}, "narration_speed は 0.5〜2.0 の数(いまは 3)"),
            ({"narration_speed": True}, "narration_speed は 0.5〜2.0 の数(いまは True)"),
            ({"narration_speed": "1.0"}, "narration_speed は 0.5〜2.0 の数(いまは '1.0')"),
            ({"layout": "tall"}, "設定 layout は wide / frame / full(いまは 'tall')"),
            ({"compact": "yes"}, "設定 compact は true / false(いまは 'yes')"),
            (
                {"compact": True, "layout": "full"},
                "compact は layout: wide / frame で使う(full で出すカードは full_cards で選ぶ)",
            ),
            ({"karaoke": 1}, "設定 karaoke は true / false(いまは 1)"),
            ({"size": "640x480"}, "size は 1920x1080 / 1080x1920"),
            ({"size": "1080x1920"}, "縦型は layout: full、ワイプなしで指定する"),
            (
                {"size": "1080x1920", "layout": "full", "wipe": "chars/a"},
                "縦型は layout: full、ワイプなしで指定する",
            ),
            (
                {"topic_title": "center"},
                "設定 topic_title は top-left / top-right / none(いまは 'center')",
            ),
        ],
    )
    def test_dies_on_invalid_setting(self, target, project, settings, expected):
        # arrange
        root = project(settings)

        # act
        with pytest.raises(SystemExit) as e:
            target(root)

        # assert
        assert str(e.value) == "エラー: " + expected

    def test_dies_with_available_styles_when_style_missing(self, target, project, tmp_path):
        # arrange
        root = project({"style": "nope"})

        # act
        with pytest.raises(SystemExit) as e:
            target(root)

        # assert
        expected = (
            "エラー: スタイル 'nope' がない。使えるのは: mine\n"
            f"探したフォルダ: {tmp_path / 'proj/styles'}, {tmp_path / 'bundled'}"
        )
        assert str(e.value) == expected

    def test_merges_settings_from_default_to_meeting(self, target, project):
        # arrange
        root = project({"voice": "Kore", "bgm_prompt": "静かな曲"})
        (root.parent / "digest-rules.md").write_text(
            "---\ngenre: council\nfps: 25\nsay_voice: Old\n---\n", encoding="utf-8"
        )
        (root.parent / "digesta.md").write_text(
            "---\nfps: 30\nvoice: Leda\ncredit: 共通\n---\n", encoding="utf-8"
        )
        (root / "digest").mkdir()
        (root / "digest/rules.md").write_text("---\ncredit: 以前の場所\n---\n", encoding="utf-8")

        # act
        ep = target(root)

        # assert
        expected = {
            "genre": "council",
            "voice_style": "Read the proceedings in Japanese in a calm, neutral, factual tone.",
            "say_voice": "Old",
            "fps": 30,
            "credit": "以前の場所",
            "voice": "Kore",
            "style": "mine",
            "bgm_prompt": "静かな曲",
            "narration": "gemini",
        }
        assert expected == {k: ep.cfg[k] for k in expected}

    def test_warns_about_unknown_setting(self, target, project, capsys):
        # arrange
        root = project({"video": "a.mp4", "zzz": 1, "foo": 2})

        # act
        target(root)

        # assert
        assert capsys.readouterr().out == "注意: 知らない設定キー(無視する): foo, zzz\n"

    @pytest.mark.parametrize(
        ("settings", "expected"),
        [
            ({}, ("say", "none")),
            ({"narration": "voicevox", "bgm": "bgm.mp3"}, ("voicevox", "bgm.mp3")),
        ],
    )
    def test_switches_to_local_tools_when_external_api_denied(
        self, target, project, settings, expected
    ):
        # arrange
        root = project({"external_api": "deny", **settings})

        # act
        ep = target(root)

        # assert
        assert (ep.cfg["narration"], ep.cfg["bgm"]) == expected

    def test_keeps_narration_that_local_file_reads_when_external_api_denied(
        self, target, project, no_local
    ):
        # arrange
        no_local.write_text(
            "def narrator(cfg, voice):\n    return 'mine', print\n", encoding="utf-8"
        )
        root = project({"external_api": "deny"})

        # act
        ep = target(root)

        # assert
        assert ep.cfg["narration"] == "gemini"

    def test_reads_style(self, target, project, tmp_path):
        # arrange
        root = project(
            {"narration_speed": 2},
            {
                "paper": 0xF0F0F0,
                "fonts": {"body": ["Zen Maru Gothic", 700]},
                "subtitle_font": "Zen Maru Gothic Bold",
                "bgm_prompt": "calm piano",
            },
        )

        # act
        ep = target(root)

        # assert
        expected = {
            "name": "m1",
            "style_dir": tmp_path / "proj/styles/mine",
            "paper": "0xf0f0f0",
            "fonts": {"body": ("Zen Maru Gothic", 700)},
            "bgm_prompt": "calm piano",
            "sub_style": True,
            "narr_style": True,
            "full_style": True,
            "cps": 12.4,
            "has_intro": False,
        }
        actual = {
            "name": ep.name,
            "style_dir": ep.style_dir,
            "paper": ep.paper,
            "fonts": ep.fonts,
            "bgm_prompt": ep.cfg["bgm_prompt"],
            "sub_style": "\nStyle: Sub,Zen Maru Gothic Bold,56," in ep.ass_head,
            "narr_style": "\nStyle: Narr,Zen Maru Gothic Bold,46," in ep.card_ass_head,
            "full_style": "\nStyle: Full,Zen Maru Gothic Bold,54," in ep.full_ass_head,
            "cps": ep.cps,
            "has_intro": ep.has_intro,
        }
        assert expected == actual

    @pytest.mark.parametrize(
        ("settings", "expected"),
        [
            (
                {},
                {
                    "size": (1920, 1080),
                    "slide_size": (1344, 756),
                    "clip_size": (1920, 1080),
                    "full_pos": "960,1000",
                    "line_width": 28,
                    "sub_x": 960,
                    "card_overlay": True,
                    "play_res": "PlayResX: 1920\nPlayResY: 1080",
                },
            ),
            (
                {"layout": "frame", "wipe": "chars/a", "wipe_sub_x": 800, "card_subs_overlay": 0},
                {
                    "size": (1920, 1080),
                    "slide_size": (1344, 756),
                    "clip_size": (1344, 756),
                    "full_pos": "960,1000",
                    "line_width": 28,
                    "sub_x": 800,
                    "card_overlay": False,
                    "play_res": "PlayResX: 1920\nPlayResY: 1080",
                },
            ),
            (
                {"layout": "full", "size": "1080x1920", "card_subs_overlay": False},
                {
                    "size": (1080, 1920),
                    "slide_size": (1080, 1920),
                    "clip_size": (1344, 756),
                    "full_pos": "500,1440",
                    "line_width": 16,
                    "sub_x": 960,
                    "card_overlay": True,
                    "play_res": "PlayResX: 1080\nPlayResY: 1920",
                },
            ),
        ],
    )
    def test_decides_screen_from_layout_and_size(self, target, project, settings, expected):
        # arrange
        root = project(settings)

        # act
        ep = target(root)

        # assert
        actual = {k: getattr(ep, k) for k in expected if k != "play_res"}
        actual["play_res"] = (
            ep.full_ass_head.split("\n", 4)[2] + "\n" + ep.full_ass_head.split("\n", 4)[3]
        )
        assert expected == actual


class TestEpCardOn:
    @pytest.fixture
    def target(self):
        from digestlib.common import Ep

        return Ep

    @pytest.mark.parametrize(
        ("settings", "expected"),
        [
            ({}, (True, True, False)),
            ({"compact": True}, (True, False, True)),
            ({"layout": "full"}, (True, False, False)),
            ({"layout": "full", "full_cards": ["recap", " chapter "]}, (False, True, False)),
        ],
    )
    def test_tells_if_card_is_shown(self, target, project, settings, expected):
        # arrange
        ep = target(project(settings))

        # act
        actual = tuple(map(ep.card_on, ("opening", "chapter", "summary")))

        # assert
        assert actual == expected


class TestEpNeedDigest:
    @pytest.fixture
    def target(self):
        from digestlib.common import Ep

        return Ep

    def test_dies_without_digest_folder(self, target, project):
        # arrange
        root = project()

        # act
        with pytest.raises(SystemExit) as e:
            target(root).need_digest()

        # assert
        assert str(e.value) == f"エラー: {root / 'digest'} がない。先に init を実行する"

    def test_makes_work_folder(self, target, project):
        # arrange
        root = project()
        (root / "digest").mkdir()

        # act
        target(root).need_digest()

        # assert
        assert (root / "digest/work").is_dir()


class TestEpNeedExternal:
    @pytest.fixture
    def target(self):
        from digestlib.common import Ep

        return Ep

    def test_dies_until_user_allows(self, target, project):
        # arrange
        ep = target(project())

        # act
        with pytest.raises(SystemExit) as e:
            ep.need_external("Lyria の BGM 生成")

        # assert
        expected = (
            "エラー: Lyria の BGM 生成 は外部 API に内容を送る。"
            "このプロジェクトではまだ確認が取れていない(external_api: ask)。"
        )
        assert str(e.value).split("\n")[0] == expected

    def test_passes_when_allowed(self, target, project):
        # arrange
        ep = target(project({"external_api": "allow"}))

        # act
        actual = ep.need_external("Lyria の BGM 生成")

        # assert
        assert actual is None


class TestEpMedia:
    @pytest.fixture
    def target(self):
        from digestlib.common import Ep

        return Ep

    def test_returns_video_of_setting(self, target, project):
        # arrange
        root = project({"video": "rec/a.mp4"})

        # act
        actual = target(root).video

        # assert
        assert actual == root / "rec/a.mp4"

    def test_finds_single_recording(self, target, project):
        # arrange
        root = project()
        (root / "a.MP4").write_bytes(b"")
        (root / "a.m4a").write_bytes(b"")

        # act
        actual = target(root).video

        # assert
        assert actual == root / "a.MP4"

    def test_returns_none_when_optional_media_missing(self, target, project):
        # arrange
        from digestlib.common import AUDIO_EXT

        root = project()

        # act
        actual = target(root).media(AUDIO_EXT, required=False)

        # assert
        assert actual is None

    @pytest.mark.parametrize(("names", "count"), [([], 0), (["a.mp4", "b.mov"], 2)])
    def test_dies_unless_exactly_one_recording(self, target, project, names, count):
        # arrange
        root = project()
        for name in names:
            (root / name).write_bytes(b"")

        # act
        with pytest.raises(SystemExit) as e:
            target(root).media()

        # assert
        expected = (
            f"エラー: 録画ファイルが {count} 個ある(.mp4/.mov/.m4v/.mkv/.webm)。"
            "会議の digesta.md の設定に video: ファイル名 を書いて指定する"
        )
        assert str(e.value) == expected


class TestEpOutputs:
    @pytest.fixture
    def target(self):
        from digestlib.common import Ep

        return Ep

    @pytest.mark.parametrize(
        ("file_names", "expected"),
        [
            (
                "en",
                [
                    "m1_summary.md",
                    "m1_notes.docx",
                    "m1_graphic_4k.png",
                    "m1_digest.mp4",
                    "m1_thumbnail.png",
                ],
            ),
            (
                "ja",
                [
                    "m1_要約.md",
                    "m1_notes.docx",
                    "m1_グラレコ_4k.png",
                    "m1_ダイジェスト.mp4",
                    "m1_サムネイル.png",
                ],
            ),
        ],
    )
    def test_names_outputs_by_file_names_setting(self, target, project, file_names, expected):
        # arrange
        root = project({"file_names": file_names, "output_dir": "dist"})
        ep = target(root)

        # act
        actual = [ep.doc("minutes", "md"), ep.doc("notes", "docx"), ep.image("4k")]
        actual += [ep.movie, ep.thumb]

        # assert
        assert actual == [root / "dist" / x for x in expected]


class TestEpGrarecoSrc:
    @pytest.fixture
    def target(self):
        from digestlib.common import Ep

        return Ep

    @pytest.mark.parametrize(
        ("files", "expected"),
        [(["grareco.html"], "grareco.html"), (["grareco.html", "grareco.mine.html"], None)],
    )
    def test_prefers_html_of_style(self, target, project, files, expected):
        # arrange
        root = project()
        (root / "digest").mkdir()
        for name in files:
            (root / "digest" / name).write_text("", encoding="utf-8")

        # act
        actual = target(root).grareco_src

        # assert
        assert actual == root / "digest" / (expected or "grareco.mine.html")


class TestEpEpisode:
    @pytest.fixture
    def target(self):
        from digestlib.common import Ep

        return Ep

    @pytest.fixture
    def digest(self, project):
        """digest/ に episode.yaml(と cuts.yaml)を書いて、会議のフォルダを返す関数"""

        def make(episode, cuts=None, settings=None, style=None):
            root = project(settings, style)
            (root / "digest").mkdir()
            (root / "digest/episode.yaml").write_text(
                yaml.safe_dump(episode, allow_unicode=True), encoding="utf-8"
            )
            if cuts is not None:
                (root / "digest/cuts.yaml").write_text(
                    yaml.safe_dump(cuts, allow_unicode=True), encoding="utf-8"
                )
            return root

        return make

    def test_dies_without_episode_yaml(self, target, project):
        # arrange
        ep = target(project())

        # act
        with pytest.raises(SystemExit) as e:
            ep.episode()

        # assert
        assert str(e.value) == "エラー: digest/episode.yaml がない"

    def test_fills_summary_to_be_drawn_as_recap(self, target, digest):
        # arrange
        episode = {"series": "表彰式", "chapters": [], "summary": {"recap": [{"text": "10名"}]}}

        # act
        actual = target(digest(episode)).episode()["summary"]

        # assert
        assert actual == {
            "who": "",
            "face": [],
            "color": "blue",
            "recap": [{"text": "10名"}],
            "n": 0,
            "title": "表彰式",
            "recap_title": "まとめ",
        }

    def test_dies_on_unknown_summary_color(self, target, digest):
        # arrange
        ep = target(digest({"chapters": [], "summary": {"color": "red"}}))

        # act
        with pytest.raises(SystemExit) as e:
            ep.episode()

        # assert
        assert (
            str(e.value)
            == "エラー: episode.yaml: summary の color は coral/magenta/orange/teal/blue/purple/green のどれか"
        )

    def test_dies_on_unknown_chapter_color(self, target, digest):
        # arrange
        ep = target(digest({"chapters": [{"title": "一", "color": "teal"}, {"title": "二"}]}))

        # act
        with pytest.raises(SystemExit) as e:
            ep.episode()

        # assert
        expected = (
            "エラー: episode.yaml: 2章の color は "
            "coral/magenta/orange/teal/blue/purple/green のどれか"
        )
        assert str(e.value) == expected

    def test_adds_topics_of_cuts_to_chapters(self, target, digest):
        # arrange
        root = digest(
            {
                "label": "定例",
                "chapters": [
                    {"title": "一", "color": "teal", "who": "山田"},
                    {"title": "二", "color": "blue"},
                ],
            },
            [
                {
                    "chapter": 1,
                    "topics": [
                        {"title": "録画", "icons": ["star"], "clips": [[0, 5]]},
                        {"title": "一枚", "slide": {"kind": "list"}},
                        {"title": "複数", "slides": [{"kind": "shot"}]},
                    ],
                }
            ],
            {"credit": "ナレーション VOICEVOX"},
            {"subtitle_font": "Zen Maru Gothic Bold", "paper": "0xf0f0f0"},
        )

        # act
        actual = target(root).episode()

        # assert
        expected = {
            "label": "定例",
            "chapters": [
                {
                    "title": "一",
                    "color": "teal",
                    "who": "山田",
                    "n": 1,
                    "face": [],
                    "topics": [
                        {"title": "録画", "icons": ["star"]},
                        {"title": "一枚", "icons": [], "slide": {"kind": "list"}},
                        {"title": "複数", "icons": [], "slides": [{"kind": "shot"}]},
                    ],
                },
                {"title": "二", "color": "blue", "who": "", "n": 2, "face": [], "topics": []},
            ],
            "number": "",
            "badge": "ダイジェスト",
            "series": "",
            "date": "",
            "credit": "ナレーション VOICEVOX",
            "slide_font": "Zen Maru Gothic",
            "slide_paper": "#f0f0f0",
        }
        assert expected == actual

    def test_adds_accent_of_style_for_portrait(self, target, digest):
        # arrange
        root = digest(
            {}, None, {"layout": "full", "size": "1080x1920"}, {"accent": "#ff0000", "paper": "red"}
        )

        # act
        actual = target(root).episode()

        # assert
        expected = {
            "label": "m1",
            "number": "",
            "badge": "ダイジェスト",
            "series": "",
            "date": "",
            "credit": "",
            "accent": "#ff0000",
            "slide_font": "sans-serif",
            "slide_paper": "red",
        }
        assert expected == actual


class TestEpCuts:
    @pytest.fixture
    def target(self):
        from digestlib.common import Ep

        return Ep

    def test_dies_without_cuts_yaml(self, target, project):
        # arrange
        ep = target(project())

        # act
        with pytest.raises(SystemExit) as e:
            ep.cuts()

        # assert
        assert str(e.value) == "エラー: digest/cuts.yaml がない"

    def test_returns_topics_by_chapter_number(self, target, project):
        # arrange
        root = project()
        (root / "digest").mkdir()
        (root / "digest/cuts.yaml").write_text(
            "- chapter: '2'\n  topics:\n    - title: 話題\n- chapter: 3\n", encoding="utf-8"
        )

        # act
        actual = target(root).cuts()

        # assert
        assert actual == {2: [{"title": "話題"}], 3: []}


class TestEpNarration:
    @pytest.fixture
    def target(self):
        from digestlib.common import Ep

        return Ep

    @pytest.fixture
    def digest(self, project):
        """digest/narration.md を書いて、会議のフォルダを返す関数"""

        def make(text):
            root = project()
            (root / "digest").mkdir()
            (root / "digest/narration.md").write_text(text, encoding="utf-8")
            return root

        return make

    def test_dies_without_narration_md(self, target, project):
        # arrange
        ep = target(project())

        # act
        with pytest.raises(SystemExit) as e:
            ep.narration()

        # assert
        assert str(e.value) == "エラー: digest/narration.md がない"

    def test_returns_cards_and_readings(self, target, digest):
        # arrange
        root = digest(
            "# 原稿\n\n"
            "## opening オープニング\nこんにちは。\n<!-- 消す -->\n定例です。\n\n"
            "## 読み\n- 山田 → やまだ\n* API: エーピーアイ\n\n"
            "## ch1\n一章です。\n"
        )
        (root.parent / "digesta.md").write_text(
            "## 用語集\n- 山田\n  - 読み: やまた\n- 鈴木\n  - 読み: すずき\n- 佐藤\n",
            encoding="utf-8",
        )
        ep = target(root)

        # act
        actual = (*ep.narration(), ep.has_intro)

        # assert
        expected = (
            {"opening": "こんにちは。 定例です。", "ch1": "一章です。"},
            {"山田": "やまだ", "鈴木": "すずき", "API": "エーピーアイ"},
            False,
        )
        assert expected == actual

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (
                "## ch1\n一章。\n## opening\n定例です。\n## intro\nめたんです。\n",
                {"opening": "めたんです。 定例です。", "ch1": "一章。"},
            ),
            (
                "## intro\nめたんです。\n## ch1\n一章。\n",
                {"opening": "めたんです。", "ch1": "一章。"},
            ),
        ],
    )
    def test_reads_intro_at_head_of_opening(self, target, digest, text, expected):
        # arrange
        ep = target(digest(text))

        # act
        actual = (*ep.narration(), ep.has_intro)

        # assert
        assert actual == (expected, {}, True)


class TestIconSource:
    @pytest.fixture
    def target(self):
        from digestlib.common import icon_source

        return icon_source

    @pytest.mark.parametrize(
        ("files", "expected"), [([], "icons.js"), (["icons.mono.js"], "icons.mono.js")]
    )
    def test_prefers_icons_of_style(self, target, tmp_path, files, expected):
        # arrange
        ep = SimpleNamespace(digest=tmp_path, cfg={"style": "mono"})
        for name in files:
            (tmp_path / name).write_text("", encoding="utf-8")

        # act
        actual = target(ep)

        # assert
        assert actual == tmp_path / expected
