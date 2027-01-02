import pytest

SPEAKERS = {"山田": "960:540:0:270", "佐藤": "960:540:960:270"}


class TestClipTurns:
    @pytest.fixture
    def target(self):
        """900〜918 秒の clip で、follow から作ったリスト"""
        from digestlib.turns import clip_turns

        return lambda **follow: clip_turns({"start": 900, "end": 918, **follow})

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
    def target(self):
        """900〜918 秒の clip の follow の (誤り, 注意)"""
        from digestlib.turns import check_follow

        return lambda follow: check_follow({"start": 900, "end": 918, "follow": follow}, SPEAKERS)

    @pytest.mark.parametrize(
        "follow",
        [
            pytest.param([[900.0, "佐藤"], [907.5, "all"], [911, "山田"]], id="話者と引きの画面"),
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
            pytest.param(None, "[[秒, 話者], ...] で書く", id="空"),
            pytest.param([], "[[秒, 話者], ...] で書く", id="1 つもない"),
            pytest.param([900, "佐藤"], "[[秒, 話者], ...] で書く", id="組のリストでない"),
            pytest.param([["佐藤", 900]], "[[秒, 話者], ...] で書く", id="順が逆"),
            pytest.param([[900, "佐藤", 905]], "[[秒, 話者], ...] で書く", id="余分な値"),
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
