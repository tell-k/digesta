import argparse
import array
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

OUT_OF_SYNC = "0,\n1024,\n3000,\n"
LOUD = array.array("h", [1000] * 16000).tobytes()
SILENT = bytes(32000)


class Page:
    """ブラウザのページの代わり。開いた URL と足した CSS を覚え、スクリーンショットはファイルを書く"""

    def __init__(self):
        self.urls, self.styles = [], []

    def goto(self, url):
        self.urls.append(url)

    def reload(self):
        pass

    def wait_for_function(self, js):
        pass

    def add_style_tag(self, content):
        self.styles.append(content)

    def evaluate(self, js):
        return 2000 if js == "window.END" else None

    def screenshot(self, path, **kw):
        Path(path).write_bytes(b"img")


class World:
    """cmd_video が外に頼む処理(検査、音声、ブラウザ、ffmpeg)の答えと、呼ばれた記録"""

    def __init__(self):
        self.errs, self.warns = [], []
        self.narr, self.voiced = {}, []  # 原稿と、音声ファイルを置くカードの名前
        self.did = True  # 本編の区切りを作り直したか
        self.bgm = None
        self.pts = "0,\n1024,\n2048,\n"  # 完成動画の音声パケットの時刻
        self.pcm = self.pcm_async = (
            None  # 完成動画の音(そのまま / 時刻どおり)。None は長さの合う無音
        )
        self.runs, self.browsers, self.page = [], 0, Page()


@pytest.fixture
def world(monkeypatch):
    from digestlib import video

    w = World()

    def cmd_narration(ep, a, quiet):
        (ep.work / "narr").mkdir(exist_ok=True)
        for name in w.voiced:
            (ep.work / "narr" / f"{name}.wav").write_bytes(b"wav")
        return w.narr

    def browser(*size):
        w.browsers += 1
        return SimpleNamespace(stop=lambda: None), SimpleNamespace(close=lambda: None), w.page

    def run(cmd, cwd=None, check=True):
        if not check:  # 失敗しても止めない実行(母音、パケットの時刻、音量)は、答えだけ返す
            return sub_run(cmd)
        w.runs.append(cmd)
        cmd[-1].write_bytes(b"mkv")

    def sub_run(cmd, **kw):
        if cmd[0] == "uv":
            return SimpleNamespace(returncode=0, stdout="母音 3 拍\n", stderr="")
        if cmd[0] == "ffprobe":
            return SimpleNamespace(stdout=w.pts)
        if "null" in cmd:
            return SimpleNamespace(stderr="Summary:\n  I:  -17.0 LUFS\n  Peak:  -1.5 dBFS\n")
        # 無音の長さは、直前の結合のコマンドに渡した映像の長さ(-t)に合わせる
        sec = float(w.runs[-1][w.runs[-1].index("-t") + 1])
        pcm = w.pcm_async if "-af" in cmd else w.pcm
        return SimpleNamespace(stdout=bytes(int(sec * 8000) * 2) if pcm is None else pcm)

    monkeypatch.setattr(video, "ensure_libass", lambda: None)
    monkeypatch.setattr(video, "check_texts", lambda ep: (w.errs, w.warns))
    monkeypatch.setattr(video, "sync_lib", lambda ep: "libkey")
    monkeypatch.setattr(video, "cmd_narration", cmd_narration)
    monkeypatch.setattr(video, "browser", browser)
    monkeypatch.setattr(video, "render_slide", lambda *a: (("img", Path("s.png")), "vkey"))
    monkeypatch.setattr(video, "build_slide_seg", lambda *a: (3.0, w.did))
    monkeypatch.setattr(video, "build_topic", lambda *a: (4.0, w.did))
    monkeypatch.setattr(video, "dur_of", lambda f: 2.0)
    monkeypatch.setattr(video, "run", run)
    monkeypatch.setattr("digestlib.edit.run", run)  # カードの区切りは edit.write_seg が書き出す
    monkeypatch.setattr("digestlib.common.run", run)  # サムネイルは common.grab_frame が抜く
    monkeypatch.setattr(video, "cmd_bgm", lambda ep, a, need: w.bgm)
    monkeypatch.setattr(video, "render_wipe", lambda ep, *a: (ep.work / "wipe.mov", "W-40", "H-40"))
    monkeypatch.setattr(
        video,
        "subprocess",
        SimpleNamespace(check_output=lambda cmd: b"48\n", run=sub_run),  # 1 区切り 48 フレーム
    )
    return w


@pytest.fixture
def meeting(tmp_path):
    """会議のフォルダ(proj/m01)を作り、Ep を返す"""

    def make(settings=None, episode=None, cuts=None):
        from digestlib.common import Ep

        root = tmp_path / "proj" / "m01"
        (root / "digest/lib").mkdir(parents=True)
        dump = lambda x: yaml.safe_dump(x, allow_unicode=True)
        if settings:
            (root / "digesta.md").write_text(f"---\n{dump(settings)}---\n", encoding="utf-8")
        episode = episode or {"chapters": [{"title": "一章", "color": "teal"}]}
        (root / "digest/episode.yaml").write_text(dump(episode), encoding="utf-8")
        cuts = [{"chapter": 1, "topics": cuts or []}]
        (root / "digest/cuts.yaml").write_text(dump(cuts), encoding="utf-8")
        (root / "digest/lib/cards.html").write_text("<html></html>", encoding="utf-8")
        return Ep(root)

    return make


class TestCmdVideo:
    @pytest.fixture
    def target(self):
        from digestlib.video import cmd_video

        return cmd_video

    @pytest.fixture
    def args(self):
        return argparse.Namespace(force=False, no_bgm=False)

    def test_dies_when_texts_have_errors(self, target, meeting, world, args):
        # arrange
        world.errs, world.warns = ["原稿がない"], ["見出しが長い"]

        # act
        with pytest.raises(SystemExit) as e:
            target(meeting(), args)

        # assert
        assert (
            str(e.value)
            == "エラー: 1 件の誤りを直してから video を実行する(digest.py plan で確かめられる)"
        )

    def test_dies_when_episode_has_no_chapters(self, target, meeting, world, args):
        # act
        with pytest.raises(SystemExit) as e:
            target(meeting(episode={"chapters": []}), args)

        # assert
        assert str(e.value) == "エラー: episode.yaml に chapters がない"

    def test_dies_when_no_card_is_planned(self, target, meeting, world, args):
        # arrange
        ep = meeting({"layout": "full", "full_cards": ""})

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, args)

        # assert
        assert (
            str(e.value)
            == "エラー: カードが 1 枚もない。layout: full でも full_cards に opening か outro を 1 つは入れる"
        )

    def test_replaces_chapter_cards_when_compact(self, target, meeting, world, args):
        # arrange
        ep = meeting(
            {"compact": True},
            {
                "chapters": [{"title": "一章", "color": "teal", "recap": ["要点"]}],
                "summary": {"recap": [{"text": "全体"}]},
            },
            [{"title": "切り抜き", "clips": [{"start": 0, "end": 5}]}],
        )

        # act
        target(ep, args)

        # assert
        actual = (ep.work / "seg/list.txt").read_text(encoding="utf-8")
        assert actual == "file 'c_opening.mkv'\nfile 't10.mkv'\nfile 'c_summary.mkv'\n"

    def test_joins_cards_and_topics_in_order(self, target, meeting, world, args, tmp_path):
        # arrange
        ep = meeting(
            {"card_subs_overlay": False},
            {
                "chapters": [{"title": "一章", "color": "teal", "recap": ["要点"]}],
                "ending": {"title": "全景"},
                "outro": {"title": "おわり"},
            },
            [
                {"title": "複数", "slides": [{"heading": "a"}, {"heading": "b"}]},
                {"title": "一枚", "slide": {"kind": "bars"}},
                {"title": "切り抜き", "clips": [{"start": 0, "end": 5}], "telop": "補足"},
            ],
        )
        ep.out.mkdir()
        ep.image("1920").write_bytes(b"png")
        (ep.lib / "cards.html").write_text('<div id="thumb"></div>', encoding="utf-8")
        (ep.work / "seg/c_opening").mkdir(parents=True)
        (ep.work / "seg/c_opening/old.jpg").write_bytes(b"old")
        world.narr = {"opening": "こんにちは。今日の会議です。", "t1-1.1": "説明"}
        world.voiced = ["opening"]
        world.bgm = tmp_path / "bgm.wav"

        # act
        target(ep, args)

        # assert
        expected = {
            "list": [
                "c_opening",
                "c_ch1",
                "t10_0",
                "t10_1",
                "t11",
                "t12",
                "c_recap1",
                "c_ending",
                "c_outro",
            ],
            "srt": (
                "1\n00:00:00,500 --> 00:00:01,360\nこんにちは。\n\n"
                "2\n00:00:01,360 --> 00:00:02,500\n今日の会議です。\n\n"
            ),
            "thumb": b"img",
            "bgm": True,
        }
        actual = {
            "list": [
                x[6:-5] for x in (ep.work / "seg/list.txt").read_text(encoding="utf-8").splitlines()
            ],
            "srt": ep.movie.with_suffix(".srt").read_text(encoding="utf-8"),
            "thumb": ep.thumb.read_bytes(),
            "bgm": world.bgm in world.runs[-1],
        }
        assert expected == actual

    def test_rebuilds_nothing_when_inputs_are_same(self, target, meeting, world, args, capsys):
        # arrange
        ep = meeting(
            {"layout": "frame"}, cuts=[{"title": "切り抜き", "clips": [{"start": 0, "end": 5}]}]
        )
        args.no_bgm = True
        target(ep, args)
        (ep.work / "thumb.png").unlink()
        ep.thumb.unlink()
        world.did = False

        # act
        target(ep, args)

        # assert
        made = [x for x in capsys.readouterr().out.splitlines() if x.startswith("作り直した部分")]
        expected = (
            1,
            ["作り直した部分: c_opening, c_ch1, t10", "作り直した部分: なし(結合のみ)"],
            False,
        )
        assert expected == (world.browsers, made, ep.thumb.exists())

    def test_takes_thumbnail_from_movie_when_no_opening(self, target, meeting, world, args, capsys):
        # arrange
        ep = meeting(
            {"layout": "full", "full_cards": "outro"},
            {
                "chapters": [{"title": "一章", "color": "teal"}],
                "ending": {"title": "全景"},
                "outro": {"title": "おわり"},
            },
            [{"title": "一枚", "slide": {"heading": "a"}}],
        )
        world.narr, world.voiced, world.did = (
            {"outro": "ありがとうございました。"},
            ["outro"],
            False,
        )

        # act
        target(ep, args)

        # assert
        expected = (
            ["t10", "c_outro"],
            b"mkv",
            (
                "注意: グラレコ画像がまだないので、エンディング(グラレコ全景)のカードは入れていない。"
                "image の後に video を再実行する"
            ),
        )
        actual = (
            [x[6:-5] for x in (ep.work / "seg/list.txt").read_text(encoding="utf-8").splitlines()],
            ep.thumb.read_bytes(),
            capsys.readouterr().out.splitlines()[-1],
        )
        assert expected == actual

    def test_overlays_wipe(self, target, meeting, world, args):
        # arrange
        ep = meeting({"wipe": "chara"})
        (ep.root.parent / "chara/sprites").mkdir(parents=True)
        (ep.root.parent / "chara/sprites/sprites.key").write_text("k", encoding="utf-8")

        # act
        target(ep, args)

        # assert
        cmd = world.runs[-1]
        expected = ("[v]", True, [".foot { right: 289px !important; }"] * 2)
        actual = (cmd[cmd.index("-map") + 1], ep.work / "wipe.mov" in cmd, world.page.styles)
        assert expected == actual

    def test_dies_when_wipe_images_are_missing(self, target, meeting, world, args):
        # arrange
        ep = meeting({"wipe": "chara"})

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, args)

        # assert
        assert str(e.value) == (
            f"エラー: ワイプの画像がまだない。先に digest.py wipe {ep.root} を実行する(設定 wipe: chara)"
        )

    @pytest.mark.parametrize(
        ("pts", "pcm", "pcm_async", "message"),
        [
            pytest.param(
                OUT_OF_SYNC,
                None,
                None,
                "音声パケットの時刻が不連続です(1 か所)。"
                "このまま配ると Google ドライブ等のプレビューで音が崩れます: ",
                id="packets",
            ),
            pytest.param(
                "0,\n",
                b"",
                None,
                "完成動画の音の長さ(0.00s)が映像の長さ(4.00s)と合いません。"
                "結合で音が欠けたかずれています: ",
                id="length",
            ),
            pytest.param(
                "0,\n",
                LOUD * 2,
                SILENT * 2,
                "時刻どおりに再生すると音が欠けます(4.0 秒分)。"
                "Google ドライブ等のプレビューで声が消えます: ",
                id="lost",
            ),
        ],
    )
    def test_exits_when_audio_is_broken(
        self, target, meeting, world, args, pts, pcm, pcm_async, message
    ):
        # arrange
        ep = meeting()
        world.pts, world.pcm, world.pcm_async = pts, pcm, pcm_async

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, args)

        # assert
        assert str(e.value) == message + str(ep.work / "digest.mp4")


class TestCmdStatus:
    @pytest.fixture
    def target(self):
        from digestlib.video import cmd_status

        return cmd_status

    @pytest.fixture
    def no_key(self, monkeypatch):
        from digestlib import video

        monkeypatch.setattr(video, "gemini_key_source", lambda: (None, None))

    def test_prints_missing_files(self, target, meeting, no_key, capsys):
        # arrange
        ep = meeting()
        (ep.digest / "episode.yaml").unlink()
        (ep.digest / "cuts.yaml").unlink()

        # act
        target(ep, None)

        # assert
        expected = [
            f"  スタイルのフォルダ: {ep.style_dir}",
            f"  プロジェクト共通(設定・ルール・用語集): {ep.digesta}(なし)",
            "  Gemini API キー: なし",
            "  × 録画: (なし。動画は cuts.yaml の slide で作る)",
            "  × digesta.md: (なし)",
            "  × minutes.md: (なし)",
            "  × グラレコ HTML: (なし)",
            "  × episode.yaml: (なし)",
            "  × cuts.yaml: (なし)",
            "  × narration.md: (なし)",
            "  × 議事録: (なし)",
            "  × deck.yaml: (なし)",
            "  × 資料: (なし)",
            "  × 画像 4K: (なし)",
            "  × 動画: (なし)",
            "  × サムネイル: (なし)",
        ]
        assert expected == capsys.readouterr().out.splitlines()[17:]

    def test_prints_existing_files(self, target, meeting, no_key, capsys):
        # arrange
        ep = meeting({"style": "doodle"})
        glossary = "## 用語集\n- digesta\n"
        ep.digesta.write_text(glossary, encoding="utf-8")
        (ep.digest / "rules.md").write_text("", encoding="utf-8")
        (ep.root.parent / "digest-rules.md").write_text("", encoding="utf-8")
        (ep.digest / "chars.yaml").write_text("- {name: a, prompt: p}\n", encoding="utf-8")
        (ep.digest / "chars").mkdir()
        (ep.digest / "chars/a.jpg").write_bytes(b"jpg")
        (ep.root / "rec.mp4").write_bytes(b"mp4")
        (ep.digest / "minutes.md").write_text("", encoding="utf-8")
        ep.out.mkdir()
        ep.doc("minutes", "md").write_text("", encoding="utf-8")
        os.utime(ep.doc("minutes", "md"), (0, 0))

        # act
        target(ep, None)

        # assert
        expected = [
            f"  スタイルのフォルダ: {ep.style_dir}",
            f"  プロジェクト共通(設定・ルール・用語集): {ep.digesta}(用語集 1 語)",
            f"  この会議(優先): {ep.digesta_local}(用語集 0 語)",
            (
                f"  注意: {ep.digest / 'rules.md'} は以前の置き場所。"
                f"中身を {ep.digesta_local} に移して消す"
            ),
            (
                f"  注意: {ep.root.parent / 'digest-rules.md'} は以前の置き場所。"
                "中身を digesta.md に移して消す"
            ),
            "  Gemini API キー: なし",
            "  キャラクター画像: a(定義 1 体)",
            "  ○ 録画: rec.mp4",
            "  ○ digesta.md: digesta.md",
            "  ○ minutes.md: digest/minutes.md",
            "  × グラレコ HTML: (なし)",
            "  ○ episode.yaml: digest/episode.yaml",
            "  ○ cuts.yaml: digest/cuts.yaml",
            "  × narration.md: (なし)",
            "  ○ 議事録: output/m01_summary.md",
            "  × deck.yaml: (なし)",
            "  × 資料: (なし)",
            "  × 画像 4K: (なし)",
            "  × 動画: (なし)",
            "  × サムネイル: (なし)",
            "  ※ minutes.md が議事録より新しい → 作り直しが必要",
        ]
        assert expected == capsys.readouterr().out.splitlines()[17:]
