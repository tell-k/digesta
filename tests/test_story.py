from types import SimpleNamespace

import pytest
import yaml

GOOD = "開封率は57%に上がった"
NO_HEADING = "見出しがない(その図で言えることを 1 文で書く)"


class TestPlain:
    @pytest.fixture
    def target(self):
        from digestlib.story import plain

        return plain

    @pytest.mark.parametrize(
        ("text", "expected"),
        [("<b>開封率</b> は\n57%", "開封率は57%"), (None, "")],
    )
    def test_removes_tags_and_spaces(self, target, text, expected):
        # act
        actual = target(text)

        # assert
        assert expected == actual


class TestHeadingIssues:
    @pytest.fixture
    def target(self):
        from digestlib.story import heading_issues

        return heading_issues

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (GOOD + "。", []),
            ("市場について", ["題名だけになっている(何が言えるかを 1 文で言い切る)"]),
            ("売上高", ["題名だけになっている(何が言えるかを 1 文で言い切る)"]),
            (
                "売上は伸びた。利益は減った",
                ["2 文に分かれている(1 文にまとめるか、片方を本文に移す)"],
            ),
            ("売上は" + "ぐ" * 33 + "んと伸びた", ["長い(41 字。目安 36 字)"]),
        ],
    )
    def test_lists_issues_of_heading(self, target, text, expected):
        # act
        actual = target(text)

        # assert
        assert expected == actual


class TestStorySlides:
    @pytest.fixture
    def target(self):
        from digestlib.story import story_slides

        return story_slides

    def test_returns_slides_in_order_of_chapters(self, target):
        # arrange
        a, b, c = {"heading": "a"}, {"heading": "b"}, {"heading": "c"}
        cuts = {
            2: [{"slide": c}],
            1: [{"clips": [{"start": 0}], "slide": a}, {"slides": [a, b]}],
            3: None,
        }

        # act
        actual = target(cuts)

        # assert
        assert actual == [(None, None), ("t1-2.1", a), ("t1-2.2", b), ("t2-1", c)]


class TestCheckStory:
    @pytest.fixture
    def target(self):
        from digestlib.story import check_story

        return check_story

    @pytest.mark.parametrize(
        ("full", "expected"),
        [(False, [f"cuts.yaml: t1-1: {NO_HEADING}"]), (True, [])],
    )
    def test_checks_headings_unless_layout_is_full(self, target, full, expected):
        # act
        actual = target(SimpleNamespace(full=full), {1: [{"slide": {"kind": "text"}}]})

        # assert
        assert expected == actual


class TestCheckSlides:
    @pytest.fixture
    def target(self):
        from digestlib.story import check_slides

        return check_slides

    @pytest.mark.parametrize(
        ("slides", "expected"),
        [
            pytest.param(
                [{"heading": GOOD}, None, {"heading": GOOD}, {"heading": GOOD}, {"heading": GOOD}],
                ["s4: text が 3 枚続いている(中身の形に合う別の型がないか見直す)"],
                id="run",
            ),
            pytest.param(
                [{"kind": "flow", "heading": "売上高"}],
                ["s0 の見出し「売上高」: 題名だけになっている(何が言えるかを 1 文で言い切る)"],
                id="heading",
            ),
            pytest.param([{"kind": "summary"}], [f"s0: {NO_HEADING}"], id="no-heading"),
            pytest.param([{}], [f"s0: {NO_HEADING}"], id="empty"),
            pytest.param([{"kind": "image"}, {"kind": "shot"}], [], id="heading-not-needed"),
            pytest.param(
                [{"kind": "bars", "heading": GOOD}, {"kind": "bars", "heading": GOOD, "note": "x"}],
                ["s0: bars に note(数字の出どころと時点)がない"],
                id="note",
            ),
            pytest.param(
                [{"kind": "shot", "items": ["［　］件"]}],
                ["s0: 空欄の［　］が残っている(素材で確かめて埋めるか、その項目を外す)"],
                id="blank",
            ),
        ],
    )
    def test_lists_warnings_of_slides(self, target, slides, expected):
        # act
        actual = target([(f"s{i}", sl) for i, sl in enumerate(slides)])

        # assert
        assert expected == actual


class TestHeadings:
    @pytest.fixture
    def target(self):
        from digestlib.story import headings

        return headings

    def test_lists_headings_of_slides(self, target):
        # arrange
        cuts = {
            1: [
                {"clips": [{"start": 0}]},
                {
                    "slides": [
                        {"heading": "<b>売上</b>は伸びた"},
                        {"title": "表紙"},
                        {"kind": "bars"},
                        None,
                    ]
                },
            ]
        }

        # act
        actual = target(cuts)

        # assert
        assert actual == [
            "  t1-2.1   売上は伸びた",
            "  t1-2.2   表紙",
            "  t1-2.3   (見出しなし)",
            "  t1-2.4   (見出しなし)",
        ]


class TestCmdStoryboard:
    @pytest.fixture
    def target(self):
        from digestlib.story import cmd_storyboard

        return cmd_storyboard

    @pytest.fixture
    def meeting(self, tmp_path):
        """会議のフォルダ(proj/m01)を作り、Ep を返す。topics は 1 章の話題"""

        def make(topics):
            from digestlib.common import Ep

            root = tmp_path / "proj" / "m01"
            (root / "digest").mkdir(parents=True)
            episode = {"chapters": [{"title": "一章", "color": "teal"}]}
            cuts = [{"chapter": 1, "topics": topics}]
            for name, data in (("episode", episode), ("cuts", cuts)):
                (root / f"digest/{name}.yaml").write_text(
                    yaml.safe_dump(data, allow_unicode=True), encoding="utf-8"
                )
            return Ep(root)

        return make

    @pytest.fixture
    def world(self, monkeypatch):
        """検査、ブラウザ、スライドの描画の代わり。errs と warns に検査の答えを入れる"""
        from digestlib import browser, check, prepare, story
        from PIL import Image

        w = SimpleNamespace(errs=[], warns=[])

        def render_slide(ep, b, e, n, t, s, sl, d, libkey, fdir, *a, still):
            # 1 枚めは連番(seq)のフォルダ、ほかは画像 1 枚で返す
            if s == 0:
                (fdir / "seq").mkdir()
                Image.new("RGB", (64, 36), "white").save(fdir / "seq/00000.jpg")
                return ("seq", fdir / "seq"), "vkey"
            Image.new("RGBA", (64, 36), "white").save(fdir / f"{s}.png")
            return ("img", fdir / f"{s}.png"), "vkey"

        closer = SimpleNamespace(close=lambda: None, stop=lambda: None)
        monkeypatch.setattr(check, "check_texts", lambda ep, narration: (w.errs, w.warns))
        monkeypatch.setattr(prepare, "sync_lib", lambda ep: "libkey")
        monkeypatch.setattr(browser, "browser", lambda: (closer, closer, None))
        monkeypatch.setattr(story, "render_slide", render_slide)
        return w

    def test_dies_when_texts_have_errors(self, target, meeting, world):
        # arrange
        world.errs, world.warns = ["原稿がない"], ["見出しが長い"]

        # act
        with pytest.raises(SystemExit) as e:
            target(meeting([]), None)

        # assert
        assert str(e.value) == "エラー: 1 件の誤りを直してから storyboard を実行する"

    def test_dies_when_no_slide(self, target, meeting, world):
        # act
        with pytest.raises(SystemExit) as e:
            target(meeting([{"title": "切り抜き", "clips": [{"start": 0, "end": 5}]}]), None)

        # assert
        assert str(e.value) == (
            "エラー: スライド(slide / slides)の話題がない。"
            "切り抜きだけの動画は plan と frames で確かめる"
        )

    def test_puts_twelve_slides_on_each_sheet(self, target, meeting, world):
        # arrange
        from PIL import Image

        ep = meeting([{"title": "複数", "slides": [{"heading": GOOD}] * 13}])
        (ep.work / "storyboard").mkdir(parents=True)
        (ep.work / "storyboard_9.png").write_bytes(b"old")

        # act
        target(ep, None)

        # assert
        actual = {}
        for f in sorted(ep.work.iterdir()):
            with Image.open(f) as im:
                actual[f.name] = im.size
        assert actual == {"storyboard_1.png": (1968, 1620), "storyboard_2.png": (1968, 414)}

    def test_prints_headings_before_drawing(self, target, meeting, world, capsys):
        # arrange
        ep = meeting([{"title": "複数", "slides": [{"heading": GOOD}, {"kind": "bars"}]}])
        (ep.digest / "narration.md").write_text("## t1-1.1\n説明\n", encoding="utf-8")

        # act
        target(ep, None)

        # assert
        expected = [
            "見出しの列(続けて読んで、話が飛ばないか確かめる):",
            f"  t1-1.1   {GOOD}",
            "  t1-1.2   (見出しなし)",
            f"2 枚 → {ep.work / 'storyboard_1.png'}",
        ]
        assert expected == capsys.readouterr().out.splitlines()
