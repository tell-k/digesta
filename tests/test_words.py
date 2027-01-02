import json

import pytest


class TestWindows:
    @pytest.fixture
    def target(self):
        from digestlib.words import windows

        return windows

    def test_returns_words_of_each_file(self, target, tmp_path):
        # arrange
        (tmp_path / "win").mkdir()
        for name, segs in {
            "10": [
                {"text": "あい", "words": [[10.0, 10.5, "あ"], [10.5, 11.0, "い"]]},
                {"text": "う", "words": []},
                {"text": "え", "words": [[12.0, 12.5, "え"]]},
            ],
            "11": [{"text": "い", "words": [[10.6, 11.1, "い"]]}],
        }.items():
            (tmp_path / f"win/{name}.json").write_text(json.dumps(segs), encoding="utf-8")

        # act
        actual = target(tmp_path)

        # assert
        assert actual == [
            [(10.0, 10.5, "あ"), (10.5, 11.0, "い"), (12.0, 12.5, "え")],
            [(10.6, 11.1, "い")],
        ]

    def test_returns_nothing_before_transcription(self, target, tmp_path):
        # act
        actual = target(tmp_path)

        # assert
        assert actual == []


class TestAlign:
    @pytest.fixture
    def target(self):
        from digestlib.words import align

        return align

    @pytest.mark.parametrize(
        ("text", "words", "expected"),
        [
            pytest.param(
                "表彰式を行います",
                [(1, 2, "表彰式"), (2, 2.5, "を"), (3, 4, " 行います")],
                [("表彰式", 1, 2), ("を", 2, 2.5), ("行います", 3, 4)],
                id="全部一致。語の間の無音は、どのかたまりにも入らない",
            ),
            pytest.param(
                "「続き、\\N次」\nです。",
                [(1, 2, "続き次"), (2, 3, "です")],
                [("「続き、\\N", 1, 1 + 2 / 3), ("次」\n", 1 + 2 / 3, 2), ("です。", 2, 3)],
                id="記号は前のかたまりに付き、改行で語が分かれる",
            ),
            pytest.param(
                "次の\\N「式」\\N◎",
                [(1, 2, "次の"), (2, 3, "式")],
                [("次の\\N", 1, 2), ("「式」\\N◎", 2, 3)],
                id="行の頭の記号は次のかたまりに付く",
            ),
            pytest.param(
                "mock.ANY",
                [(1, 2, "Mock"), (2, 3, "Any")],
                [("mock.", 1, 2), ("ANY", 2, 3)],
                id="大文字と小文字の違いは同じとみなす",
            ),
            pytest.param(
                "㍻29年㈱",
                [(1, 2, "平成"), (2, 3, "29年"), (3, 4, "株")],
                [("㍻", 1, 2), ("29年", 2, 3), ("㈱", 3, 4)],
                id="NFKC で 1 文字が複数の文字になる",
            ),
            pytest.param(
                "あいうえおか子供\\N等きくけこさし",
                [(0, 2, "あいうえおか"), (2, 5, "こども"), (5, 6, "きくけこさし")],
                [("あいうえおか", 0, 2), ("子供\\N", 2, 4), ("等", 4, 5), ("きくけこさし", 5, 6)],
                id="一致しない文字は、前後の時刻の間を等分する",
            ),
            pytest.param(
                "えあいうえおかきくけ\\Nこ",
                [(1, 5, "あいうえおかきくけ")],
                [("え", 0, 1), ("あいうえおかきくけ\\N", 1, 5), ("こ", 5, 6)],
                id="端の一致しない文字は、字幕の始まりと終わりまでの間に入る",
            ),
            pytest.param(
                "受賞された皆様にお祝い",
                [(1, 2, "受賞"), (2, 3, "された皆様"), (3, 4, "お祝い")],
                [("受賞", 1, 2), ("された皆様に", 2, 3), ("お祝い", 3, 4)],
                id="時刻の空きがない一致しない文字は、前のかたまりに付く",
            ),
            pytest.param(
                "あいう",
                [(-1, -0.4, "あ"), (-0.2, 1, "あ"), (0.5, 2, "い"), (6.2, 7, "う"), (6.4, 7, "う")],
                [("あ", 0, 1), ("い", 1, 2), ("う", 6.2, 7)],
                id="前後 0.3 秒までの語を使い、重なる語は前から後ろへ進める",
            ),
        ],
    )
    def test_assigns_time_to_every_character(self, target, text, words, expected):
        # act
        actual = target(text, words, 0, 6)

        # assert
        assert ([x[0] for x in actual], [x[1:] for x in actual]) == (
            [x[0] for x in expected],
            [pytest.approx(x[1:]) for x in expected],
        )

    @pytest.mark.parametrize(
        ("text", "matched"),
        [
            ("あいうえか", True),  # 5 文字のうち 4 文字が一致
            ("あいうかき", False),
            ("{\\b1}あいうえお", False),
            ("あいうえお}", False),
            ("……", False),
        ],
    )
    def test_gives_up_unless_enough_characters_match(self, target, text, matched):
        # act
        actual = target(text, [(0, 5, "あいうえお")], 0, 5)

        # assert
        assert (actual is not None) == matched


class TestAlignBest:
    @pytest.fixture
    def target(self):
        from digestlib.words import align_best

        return align_best

    def test_uses_window_that_matches_best(self, target):
        # arrange
        cut = [(0.0, 1.0, "表彰")]
        full = [(0.2, 1.2, "表彰"), (1.2, 2.0, "します")]

        # act
        actual = target("表彰します", [cut, full, [(0.1, 2.0, "表彰しま")]], 0, 2)

        # assert
        assert actual == [("表彰", 0.2, 1.2), ("します", 1.2, 2.0)]

    def test_returns_none_without_windows(self, target):
        # act
        actual = target("表彰します", [], 0, 2)

        # assert
        assert actual is None


class TestSpoken:
    @pytest.fixture
    def target(self):
        from digestlib.words import spoken

        return spoken

    @pytest.mark.parametrize(
        ("phrase", "expected"),
        [
            pytest.param("１５０万人", [11.0], id="語をまたぐ言葉と全角の数字"),
            pytest.param("増え", [12.0, 31.0], id="2 回言った言葉"),
            pytest.param("会場", [], id="clips の外で言った言葉"),
            pytest.param("拍手", [], id="言っていない言葉"),
            pytest.param("!?", [], id="読む文字がない"),
        ],
    )
    def test_returns_when_phrase_starts_in_clips(self, target, phrase, expected):
        # arrange
        first = [(10, 11, "就業者は"), (11, 11.5, "150"), (11.5, 12, "万人"), (12, 13, "増えた")]
        again = [(11.1, 11.5, "150"), (11.5, 12, "万人"), (20, 21, "会場"), (31, 32, "増える")]
        clips = [{"start": 10, "end": 14}, {"start": 30, "end": 34}]

        # act
        actual = target(phrase, [first, again], clips)

        # assert
        assert actual == expected
