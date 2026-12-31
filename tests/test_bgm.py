import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml


@pytest.fixture
def meeting(tmp_path, monkeypatch):
    """digest/ がある会議を作る関数。設定を渡すと Ep を返す"""
    from digestlib import common

    monkeypatch.delenv("DIGESTA_STYLES_PATH", raising=False)

    def make(settings):
        root = tmp_path / "proj/m1"
        (root / "digest").mkdir(parents=True)
        mine = tmp_path / "proj/styles/mine"
        mine.mkdir(parents=True)
        (mine / "style.yaml").write_text("bgm_prompt: calm piano\n", encoding="utf-8")
        cfg = {"style": "mine", "styles_path": "styles", "external_api": "allow", **settings}
        (root / "digesta.md").write_text("---\n" + yaml.safe_dump(cfg) + "---\n", encoding="utf-8")
        return common.Ep(root)

    return make


@pytest.fixture
def tools(monkeypatch):
    """ffmpeg / ffprobe / Lyria の代わり。曲の長さ(秒)を渡すと、呼ばれた内容を覚える辞書を返す"""
    from digestlib import bgm

    def fake(seconds):
        calls = {"ffmpeg": [], "lyria": []}

        def run(cmd):
            calls["ffmpeg"].append([str(c) for c in cmd])
            Path(cmd[-1]).write_bytes(b"wav%d" % len(calls["ffmpeg"]))
            return subprocess.CompletedProcess(cmd, 0, "", "")

        def gemini_audio(body, what):
            calls["lyria"].append((body, what))
            return b"mp3"

        monkeypatch.setattr(bgm, "run", run)
        monkeypatch.setattr(bgm, "gemini_audio", gemini_audio)
        monkeypatch.setattr(bgm, "dur_of", lambda p: seconds)
        return calls

    return fake


class TestCmdBgm:
    @pytest.fixture
    def target(self):
        from digestlib.bgm import cmd_bgm

        return cmd_bgm

    def test_returns_none_without_bgm(self, target, meeting):
        # arrange
        ep = meeting({"bgm": "none"})

        # act
        actual = target(ep, SimpleNamespace(cmd="video"))

        # assert
        assert actual is None

    def test_generates_with_lyria_and_copies_long_enough_music(
        self, target, meeting, tools, capsys
    ):
        # arrange
        ep = meeting({"bgm_model": "lyria-x"})
        calls = tools(600.0)
        bd = ep.work / "bgm"

        # act
        actual = target(ep, SimpleNamespace(cmd="bgm", force=False))

        # assert
        expected = {
            "path": bd / "bgm_long.wav",
            "long": b"wav1",
            "lyria": [({"model": "lyria-x", "input": "calm piano"}, "Lyria")],
            "ffmpeg": [
                ["ffmpeg", "-v", "error", "-y", "-i", str(bd / "bgm_raw")]
                + ["-ar", "48000", "-ac", "2", str(bd / "bgm.wav")]
            ],
            "raw_left": False,
            "out": "BGM 生成: 600.0s\n",
        }
        result = {
            "path": actual,
            "long": actual.read_bytes(),
            "lyria": calls["lyria"],
            "ffmpeg": calls["ffmpeg"],
            "raw_left": (bd / "bgm_raw").exists(),
            "out": capsys.readouterr().out,
        }
        assert expected == result

    @pytest.mark.parametrize(
        ("a", "expected"),
        [
            (SimpleNamespace(cmd="bgm", force=False), 1),
            (SimpleNamespace(cmd="bgm", force=True), 2),
            (SimpleNamespace(cmd="video", force=True), 1),
            (SimpleNamespace(cmd="video"), 1),
        ],
    )
    def test_generates_again_only_when_bgm_command_is_forced(
        self, target, meeting, tools, a, expected
    ):
        # arrange
        ep = meeting({})
        calls = tools(600.0)
        target(ep, a)

        # act
        target(ep, a)

        # assert
        assert len(calls["lyria"]) == expected

    def test_dies_before_sending_when_external_api_is_not_allowed(self, target, meeting, tools):
        # arrange
        ep = meeting({"external_api": "ask"})
        calls = tools(600.0)

        # act
        with pytest.raises(SystemExit):
            target(ep, SimpleNamespace(cmd="bgm", force=False))

        # assert
        assert calls["lyria"] == []

    def test_dies_when_music_file_missing(self, target, meeting):
        # arrange
        ep = meeting({"bgm": "music/a.mp3"})

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(cmd="video"))

        # assert
        assert str(e.value) == f"エラー: bgm のファイルがない: {ep.root / 'music/a.mp3'}"

    def test_loops_short_music_file_with_crossfade_once(self, target, meeting, tools):
        # arrange
        ep = meeting({"bgm": "a.mp3"})
        (ep.root / "a.mp3").write_bytes(b"mp3")
        calls = tools(64.0)
        src, long = str(ep.work / "bgm/bgm.wav"), str(ep.work / "bgm/bgm_long.wav")
        target(ep, SimpleNamespace(cmd="video"), need=170)

        # act
        actual = target(ep, SimpleNamespace(cmd="video"), need=170)

        # assert
        head = ["ffmpeg", "-v", "error", "-y", "-i"]
        chain = (
            "[0:a][1:a]acrossfade=d=4:c1=tri:c2=tri[x1];[x1][2:a]acrossfade=d=4:c1=tri:c2=tri[x2]"
        )
        expected = (
            long,
            [
                [*head, str(ep.root / "a.mp3"), "-ar", "48000", "-ac", "2", src],
                [*head, src, "-i", src, "-i", src, "-filter_complex", chain, "-map", "[x2]", long],
            ],
        )
        assert expected == (str(actual), calls["ffmpeg"])
