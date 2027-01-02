from types import SimpleNamespace

import pytest

SPEAKERS = {"山田": "960:540:0:270", "佐藤": "960:540:960:270"}
VTT = """\
WEBVTT

00:15:00.000 --> 00:15:08.000
<v 山田>始めます</v>

00:15:08.500 --> 00:15:20.000
<v 佐藤>お願いします</v>

00:30:00.000 --> 00:30:05.000
<v 鈴木>遅れました</v>
"""


@pytest.fixture
def ep(tmp_path):
    """会議の代わり。フォルダと設定 speakers だけを持つ"""
    (tmp_path / "rec.vtt").write_text(VTT, encoding="utf-8")
    return SimpleNamespace(root=tmp_path, cfg={"speakers": SPEAKERS})


class TestByCaptions:
    @pytest.fixture
    def target(self):
        """10〜30 秒の clip で、発言 (始まり, 終わり, 話者) から作ったリスト"""
        from digestlib.turns import by_captions

        return lambda *rows: by_captions([[*x, "文"] for x in rows], 10, 30, SPEAKERS)

    @pytest.mark.parametrize(
        ("rows", "expected"),
        [
            pytest.param([], [(10, 30, "all")], id="発言がない"),
            pytest.param(
                [(0, 20, "山田"), (20, 99, "佐藤")],
                [(10, 20, "山田"), (20, 30, "佐藤")],
                id="clip の外は見ない",
            ),
            pytest.param(
                [(10, 18, "山田"), (15, 30, "佐藤")],
                [(10, 15, "山田"), (15, 18, "all"), (18, 30, "佐藤")],
                id="重なる所は引きの画面",
            ),
            pytest.param(
                [(10, 18, "山田"), (15, 25, "山田"), (25, 30, "佐藤")],
                [(10, 25, "山田"), (25, 30, "佐藤")],
                id="同じ人の字幕どうしの重なりは気にしない",
            ),
            pytest.param(
                [(10, 20, "鈴木"), (20, 30, "山田")],
                [(10, 20, "all"), (20, 30, "山田")],
                id="知らない名前は引きの画面",
            ),
            pytest.param(
                [(10, 18.5, "山田"), (20, 30, "佐藤")],
                [(10, 20, "山田"), (20, 30, "佐藤")],
                id="1.5 秒までの沈黙は前の人のまま",
            ),
            pytest.param(
                [(10, 18, "山田"), (20, 30, "佐藤")],
                [(10, 18, "山田"), (18, 20, "all"), (20, 30, "佐藤")],
                id="長い沈黙は引きの画面",
            ),
            pytest.param(
                [(10, 20, "山田"), (20, 21.9, "佐藤"), (21.9, 30, "山田")],
                [(10, 30, "山田")],
                id="2 秒に満たない発言では切り替えない",
            ),
            pytest.param(
                [(10, 20, "山田"), (20, 22, "佐藤"), (22, 30, "山田")],
                [(10, 20, "山田"), (20, 22, "佐藤"), (22, 30, "山田")],
                id="2 秒の発言では切り替える",
            ),
            pytest.param(
                [(10.2, 11, "佐藤"), (11, 30, "山田")],
                [(10, 30, "山田")],
                id="先頭の短い区間は次に含める",
            ),
            pytest.param([(10, 11, "山田"), (11, 11, "佐藤")], [(10, 30, "all")], id="長さが 0"),
        ],
    )
    def test_decides_whom_to_show(self, target, rows, expected):
        # act
        actual = target(*rows)

        # assert
        assert actual == expected

    def test_keeps_speaker_interrupted_by_nods(self, target):
        # arrange
        nods = [(x, x + 0.3, "山田") for x in (19.5, 21.5, 23.5, 25.5)]

        # act
        actual = target((10, 18, "山田"), (18, 30, "佐藤"), *nods)

        # assert
        assert actual == [(10, 18, "山田"), (18, 30, "佐藤")]


class TestClipTurns:
    @pytest.fixture
    def target(self, ep):
        """900〜918 秒の clip で、follow から作ったリスト"""
        from digestlib.turns import clip_turns

        return lambda **follow: clip_turns(ep, {"start": 900, "end": 918, **follow})

    def test_reads_speakers_of_captions(self, target):
        # act
        actual = target(follow="speakers")

        # assert
        assert actual == [(900, 908.5, "山田"), (908.5, 918, "佐藤")]

    @pytest.mark.parametrize(
        ("rows", "expected"),
        [
            pytest.param(
                [[900.0, "佐藤"], [907.5, "all"], [911, "山田"]],
                [(900, 907.5, "佐藤"), (907.5, 911, "all"), (911, 918, "山田")],
                id="clip を隙間なく覆う",
            ),
            pytest.param(
                [[905, "佐藤"]],
                [(900, 905, "all"), (905, 918, "佐藤")],
                id="最初の時刻より前は引きの画面",
            ),
            pytest.param(
                [[900, "佐藤"], [905, "佐藤"], [910, "山田"]],
                [(900, 910, "佐藤"), (910, 918, "山田")],
                id="同じ話者が続けば 1 つにまとめる",
            ),
        ],
    )
    def test_covers_clip_by_hand(self, target, rows, expected):
        # act
        actual = target(follow=rows)

        # assert
        assert actual == expected

    def test_returns_nothing_without_follow(self, target):
        # act
        actual = target()

        # assert
        assert actual == []


class TestCheckSpeakers:
    @pytest.fixture
    def target(self):
        from digestlib.turns import check_speakers

        return lambda speakers: check_speakers(speakers, (1920, 1080))

    def test_accepts_areas_in_recording(self, target):
        # act
        actual = target(SPEAKERS)

        # assert
        assert actual == []

    @pytest.mark.parametrize(
        ("speakers", "expected"),
        [
            pytest.param(["山田"], "名前: 幅:高さ:左:上 の組で書く", id="組でない"),
            pytest.param(
                {"山田": "961:540:960:0"}, "山田 は録画(1920x1080)の中", id="画面の外に出る"
            ),
            pytest.param({"山田": "左半分"}, "(いまは '左半分')", id="領域の形でない"),
            pytest.param({"all": "1920:1080:0:0"}, "all は書けない", id="引きの画面の名前"),
        ],
    )
    def test_reports_one_error(self, target, speakers, expected):
        # act
        actual = target(speakers)

        # assert
        assert (len(actual), expected in actual[0]) == (1, True)


class TestCheckFollow:
    @pytest.fixture
    def target(self, ep):
        """900〜918 秒の clip の follow の (誤り, 注意)"""
        from digestlib.turns import check_follow

        return lambda follow, start=900: check_follow(
            ep, {"start": start, "end": start + 18, "follow": follow}
        )

    @pytest.mark.parametrize(
        "follow",
        [
            pytest.param([[900.0, "佐藤"], [907.5, "all"], [911, "山田"]], id="話者と引きの画面"),
            pytest.param("speakers", id="字幕から"),
            pytest.param(
                [[900 + i * 3, x] for i, x in enumerate(["山田", "佐藤"] * 3)],
                id="18 秒に 5 回の切り替え",
            ),
        ],
    )
    def test_accepts_valid_follow(self, target, follow):
        # act
        actual = target(follow)

        # assert
        assert actual == ([], [])

    @pytest.mark.parametrize(
        ("follow", "expected"),
        [
            pytest.param(None, "follow は speakers か [[秒, 話者], ...] で書く", id="空"),
            pytest.param([], "follow は speakers か [[秒, 話者], ...] で書く", id="1 つもない"),
            pytest.param(
                [900, "佐藤"],
                "follow は speakers か [[秒, 話者], ...] で書く",
                id="組のリストでない",
            ),
            pytest.param(
                [["佐藤", 900]], "follow は speakers か [[秒, 話者], ...] で書く", id="順が逆"
            ),
            pytest.param(
                [[900, "佐藤", 905]],
                "follow は speakers か [[秒, 話者], ...] で書く",
                id="余分な値",
            ),
            pytest.param(
                [[900, "鈴木"], [905, "山田"], [910, "鈴木"]],
                "follow の 鈴木 が digesta.md の speakers にない",
                id="知らない名前",
            ),
            pytest.param(
                [[905, "佐藤"], [905, "山田"]], "早い順に並んでいない", id="同じ時刻が 2 つ"
            ),
            pytest.param(
                [[899.5, "佐藤"], [905, "山田"], [918, "佐藤"]],
                "899.5、918 秒が clip 900-918 の外",
                id="clip の外",
            ),
        ],
    )
    def test_reports_one_error(self, target, follow, expected):
        # act
        errs, warns = target(follow)

        # assert
        assert (len(errs), expected in errs[0], warns) == (1, True, [])

    def test_warns_when_screen_changes_too_often(self, target):
        # act
        errs, warns = target([[900 + i * 2, x] for i, x in enumerate(["山田", "佐藤"] * 4)])

        # assert
        assert (errs, len(warns), "7 回切り替わる" in warns[0]) == ([], 1, True)

    @pytest.mark.parametrize(
        ("speakers", "vtt", "expected"),
        [
            pytest.param({}, VTT, "digesta.md の speakers が要る", id="speakers が空"),
            pytest.param(SPEAKERS, "", "話者名の入った字幕", id="字幕がない"),
            pytest.param(
                SPEAKERS,
                "00:15:00.000 --> 00:15:08.000\n始めます\n",
                "話者名の入った字幕",
                id="字幕に名前がない",
            ),
        ],
    )
    def test_requires_speakers_and_named_captions(self, target, ep, speakers, vtt, expected):
        # arrange
        ep.cfg["speakers"] = speakers
        (ep.root / "rec.vtt").write_text(vtt, encoding="utf-8")

        # act
        errs, warns = target("speakers")

        # assert
        assert (len(errs), expected in errs[0], warns) == (1, True, [])

    def test_warns_unknown_speaker_of_captions(self, target):
        # act
        errs, warns = target("speakers", start=1795)

        # assert
        assert (errs, len(warns), "話す 鈴木 が" in warns[0]) == ([], 1, True)
