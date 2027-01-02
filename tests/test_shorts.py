import json
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

SHORT = {
    "name": "any",
    "title": "何と比べても正しい",
    "top": "700:526:148:44",
    "bottom": "278:156:967:44",
    "clips": [{"start": 10, "end": 14, "subs": [[10.5, 13, "比べます"]]}],
}


@pytest.fixture
def ep(tmp_path):
    """会議の代わり。録画と digest / work / output の場所だけを持つ"""
    for name in ("digest", "work/win"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "rec.mp4").write_bytes(b"video")
    return SimpleNamespace(
        name="m1",
        digest=tmp_path / "digest",
        work=tmp_path / "work",
        out=tmp_path / "output",
        video=tmp_path / "rec.mp4",
        fps=24,
        paper="0xffffff",
        cfg={"clean_audio": True},
        full_ass_head="PlayResX: 1920\nPlayResY: 1080\n",
        need_digest=lambda: None,
        cuts=lambda required: {},
    )


class TestLoadShorts:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import load_shorts

        return load_shorts

    def test_reads_list(self, target, ep):
        # arrange
        (ep.digest / "shorts.yaml").write_text("- {name: any}\n", encoding="utf-8")

        # act
        actual = target(ep)

        # assert
        assert actual == [{"name": "any"}]

    def test_dies_without_file(self, target, ep):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep)

        # assert
        assert "digest/shorts.yaml がない" in str(e.value)


class TestFrameSize:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import frame_size

        return frame_size

    def test_reads_first_video_stream(self, target, monkeypatch):
        # arrange
        monkeypatch.setattr("subprocess.check_output", lambda cmd: b"1280,720,\n")

        # act
        actual = target("rec.mp4")

        # assert
        assert actual == (1280, 720)


class TestCheckShorts:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import check_shorts

        return lambda shorts: check_shorts(shorts, (1280, 720), lambda c: c.get("subs"))

    def test_accepts_valid_short(self, target):
        # act
        actual = target([SHORT])

        # assert
        assert actual == ([], [])

    @pytest.mark.parametrize(
        ("shorts", "expected"),
        [
            pytest.param([], "ショートのリストを書く", id="空"),
            pytest.param(["any"], "1 本目が", id="組でない"),
            pytest.param([{**SHORT, "name": "../a"}], "name は半角", id="使えない名前"),
            pytest.param([SHORT, SHORT], "同じ name が 2 つ", id="名前の重複"),
            pytest.param([{**SHORT, "title": ""}], "title(上に出す見出し)がない", id="見出しなし"),
            pytest.param([{**SHORT, "top": "700:526"}], "top は録画(1280x720)", id="領域の形"),
            pytest.param([{**SHORT, "top": "0:526:0:0"}], "top は録画(1280x720)", id="幅が 0"),
            pytest.param(
                [{**SHORT, "bottom": "400:156:967:44"}],
                "bottom は録画(1280x720)",
                id="右にはみ出す",
            ),
            pytest.param(
                [{**SHORT, "bottom": "278:700:967:44"}],
                "bottom は録画(1280x720)",
                id="下にはみ出す",
            ),
            pytest.param(
                [{**SHORT, "clips": [{"start": 1}]}], "clips に start と", id="終わりなし"
            ),
            pytest.param(
                [{**SHORT, "clips": [{"start": 2, "end": 1}]}], "clips に start と", id="時刻が逆"
            ),
        ],
    )
    def test_reports_one_error(self, target, shorts, expected):
        # act
        errs, _ = target(shorts)

        # assert
        assert (len(errs), expected in errs[0]) == (1, True)

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            ({"title": "あ" * 29}, "title が長い"),
            ({"clips": [{"start": 0, "end": 61, "subs": [[0, 1, "a"]]}]}, "61 秒ある"),
            ({"clips": [{"start": 0, "end": 5}]}, "字幕のない clip"),
        ],
    )
    def test_warns_without_stopping(self, target, change, expected):
        # act
        errs, warns = target([{**SHORT, **change}])

        # assert
        assert (errs, len(warns), expected in warns[0]) == ([], 1, True)


class TestClipSubs:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import clip_subs

        return clip_subs

    @pytest.fixture
    def cuts(self):
        late, early = [[12, 14, "後"], [13.5, 19, "外"]], [[9, 12, "前"], [1, 2, "外"]]
        return {
            1: [{"slide": {}}, {"clips": [{"subs": late}]}],
            2: [{"clips": [{"subs": early}, {"start": 0}]}],
        }

    @pytest.mark.parametrize(
        ("own", "expected"),
        [
            pytest.param({}, [[9, 12, "前"], [12, 14, "後"]], id="cuts.yaml から時刻の順に"),
            pytest.param({"subs": [[11, 12, "自前"]]}, [[11, 12, "自前"]], id="clip の字幕を優先"),
            pytest.param({"subs": None}, [], id="字幕なしを明示"),
        ],
    )
    def test_returns_subs_of_clip(self, target, cuts, own, expected):
        # act
        actual = target({"start": 10, "end": 14, **own}, cuts)

        # assert
        assert actual == expected


class TestOneLine:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import one_line

        return one_line

    @pytest.mark.parametrize(
        ("text", "expected"),
        [("表彰\\Nします", "表彰します"), ("unit\ntest を", "unit test を"), ("A\n社", "A社")],
    )
    def test_removes_line_breaks(self, target, text, expected):
        # act
        actual = target(text)

        # assert
        assert actual == expected


class TestFold:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import fold

        return fold

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("なるほど", ["なるほど"], id="1 行に入る"),
            pytest.param(
                "このmock.ANYは一体どうやって作られているのか",
                ["このmock.ANYは一体\\Nどうやって作られているのか"],
                id="単語の途中で折らない",
            ),
            pytest.param(
                "標準ライブラリの中にはmock.ANYというものがありまして",
                ["標準ライブラリの中には", "mock.ANYと\\Nいうものがありまして"],
                id="2 画面に分けるときは長さをそろえる",
            ),
            pytest.param(
                "標準のライブラリの中には、どんな値と比べても必ず等しくなる部品があります",
                ["標準のライブラリの中には、", "どんな値と比べても必ず\\N等しくなる部品があります"],
                id="読点で分ける",
            ),
            pytest.param(
                "はい、今日はですね、標準ライブラリのとても便利な機能をひとつ紹介したあとで、それがどうやって作られているのかを一緒に見ていきたいと思います",
                [
                    "はい、今日はですね、",
                    "標準ライブラリのとても便利な\\N機能をひとつ紹介したあとで、",
                    "それがどうやって\\N作られているのかを",
                    "一緒に見ていきたいと思います",
                ],
                id="3 画面以上",
            ),
            pytest.param("   ", [], id="空白だけ"),
        ],
    )
    def test_breaks_between_phrases(self, target, text, expected):
        # act
        actual = target(text, 16)

        # assert
        assert actual == expected


class TestSplitSub:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import split_sub

        return split_sub

    def test_splits_by_length_without_words(self, target):
        # act
        actual = target("あ" * 64, 10, 20, None)

        # assert
        half = "あ" * 16 + "\\N" + "あ" * 16
        assert actual == [(half, 10, 15, None), (half, 15, 20, None)]

    def test_splits_when_words_are_spoken(self, target):
        # arrange
        first, second = (
            "標準のライブラリの中には、",
            "どんな値と比べても必ず等しくなる部品があります",
        )
        chunks = [(first + " ", 10, 24), (second, 30, 53)]

        # act
        actual = target(first + " " + second, 9.5, 60, chunks)

        # assert
        assert [(x.replace("\\N", ""), a, b, c[0][:2]) for x, a, b, c in actual] == [
            (first, 9.5, 30, ("標", 10)),
            (second, 30, 60, ("ど", 30)),
        ]

    def test_keeps_line_break_in_two_lines(self, target):
        # arrange
        text = "か" * 20

        # act
        ((line, _, _, cells),) = target(text, 0, 20, [(text, 0, 20)])

        # assert
        broken = "か" * 16 + "\\N" + "か" * 4
        assert (line, "".join(x[0] for x in cells), len(cells)) == (broken, broken, 20)


class TestPanel:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import panel

        return panel

    @pytest.mark.parametrize(
        ("crop", "expected"),
        [
            pytest.param("1600:900:0:0", (1080, 608), id="幅いっぱい"),
            pytest.param("500:1000:0:0", (400, 800), id="高さの上限に合わせる"),
        ],
    )
    def test_fits_screen(self, target, crop, expected):
        # act
        actual = target(crop, 800)

        # assert
        assert actual == expected


class TestDraw:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import draw

        return draw

    def test_stacks_two_areas_with_title_and_subs(self, target, ep):
        # arrange
        ep.cfg["clean_audio"] = False
        words = [[11, 12, "比べ"], [12, 13, "ます"]]
        (ep.work / "win/10.json").write_text(json.dumps([{"words": words}]), encoding="utf-8")
        second = {"start": 30, "end": 32, "subs": [[30, 31, "要約の文"], [32.5, 33, "外"]]}
        short = {**SHORT, "clips": [*SHORT["clips"], second]}

        # act
        ass, inputs, fc, d = target(ep, short, {})

        # assert
        at = "Full,,0,0,0,,{\\pos(500,1197)}"
        color = "{\\1c&H3CE1FF&\\2c&HFFFFFF&}"
        sung = "{\\k50}{\\kf50}比{\\kf50}べ{\\kf50}ま{\\kf50}す"
        expected = {
            "ass": [
                "PlayResX: 1080",
                "PlayResY: 1920",
                f"Dialogue: 0,0:00:00.50,0:00:03.00,{at}{color}{sung}",
                f"Dialogue: 0,0:00:04.00,0:00:05.00,{at}要約の文",
                "Dialogue: 1,0:00:00.00,0:00:06.00,Sub,Topic,0,0,0,,{\\pos(540,190)\\fs66\\b1}何と比べても正しい",
            ],
            "starts": ["10.000", "30.000"],
            "panels": [True, True, True, True, True],
            "length": 6,
        }
        actual = {
            "ass": ass.splitlines(),
            "starts": [x for before, x in pairwise(inputs) if before == "-ss"],
            "panels": [
                "crop=700:526:148:44,scale=1080:812:" in fc,
                "crop=278:156:967:44,scale=1080:606:" in fc,
                "overlay=(W-w)/2:300:" in fc,
                "drawbox=y=1112:h=170:" in fc,
                "overlay=(W-w)/2:1282:" in fc,
            ],
            "length": d,
        }
        assert actual == expected


class TestDrawLooseMatch:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import draw

        return draw

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("これは何が来てもTrueです", True, id="英語の綴りに直した字幕"),
            pytest.param("比較の結果はいつも同じ", False, id="要約した字幕"),
        ],
    )
    def test_colors_reworded_sub_only(self, target, ep, text, expected):
        # arrange
        words = [[10, 12, "これは何が来ても"], [12, 13, "トゥルー"], [13, 13.5, "です"]]
        (ep.work / "win/10.json").write_text(json.dumps([{"words": words}]), encoding="utf-8")
        short = {**SHORT, "clips": [{"start": 10, "end": 14, "subs": [[10, 13.5, text]]}]}

        # act
        ass, *_ = target(ep, short, {})

        # assert
        assert ("\\kf" in ass) is expected


class TestCmdShort:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import cmd_short

        return cmd_short

    @pytest.fixture
    def built(self, ep, monkeypatch):
        """ffmpeg を使う処理の代わり。書き出した名前と、検査した長さを控える"""
        from digestlib import shorts

        calls = []
        (ep.digest / "shorts.yaml").write_text(
            yaml.safe_dump([SHORT, {**SHORT, "name": "two"}], allow_unicode=True), encoding="utf-8"
        )

        def encode(ep, seg, order, mix, graph, vmap, total, out):
            calls.append(order[0])
            Path(out).write_bytes(order[0].encode())

        monkeypatch.setattr(shorts, "frame_size", lambda v: (1280, 720))
        monkeypatch.setattr(shorts, "ensure_libass", lambda: None)
        monkeypatch.setattr(shorts, "sync_lib", lambda ep, with_episode: None)
        monkeypatch.setattr(shorts, "write_seg", lambda *a: None)
        monkeypatch.setattr(
            shorts, "join_voice", lambda ep, seg, order: ("voice.wav", 4.0, [96], [(0, 1, "字幕")])
        )
        monkeypatch.setattr(shorts, "encode", encode)
        monkeypatch.setattr(shorts, "check_audio", lambda f, total: calls.append(total))
        return calls

    def test_writes_every_short(self, target, ep, built, capsys):
        # act
        target(ep, SimpleNamespace(args=[], force=False))

        # assert
        actual = (built, sorted(f.name for f in ep.out.iterdir()))
        names = [f"m1_short_{n}.{x}" for n in ("any", "two") for x in ("mp4", "srt", "vtt")]
        assert actual == (["any", 4.0, "two", 4.0], names)

    @pytest.mark.parametrize(
        ("force", "expected"), [(False, ["two", 4.0]), (True, ["two", 4.0, "two", 4.0])]
    )
    def test_rebuilds_named_short_only_when_forced(self, target, ep, built, force, expected):
        # arrange
        target(ep, SimpleNamespace(args=["two"], force=False))

        # act
        target(ep, SimpleNamespace(args=["two"], force=force))

        # assert
        assert built == expected

    def test_dies_on_unknown_name(self, target, ep, built):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(args=["three"], force=False))

        # assert
        assert ("three(あるのは any / two)" in str(e.value), built) == (True, [])
