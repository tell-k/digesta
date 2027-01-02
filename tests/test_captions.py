import pytest

TEAMS_MD = """\
ただの行
**![](media/a.png){width="0.3in"}田中 太郎** 0:05\\
こんにちは。\\
よろしく。
**鈴木** 0:10

**佐藤** 1:02:03
進めます。
"""


@pytest.fixture
def root(tmp_path):
    """会議のフォルダ(digest/work まで作ってある)"""
    d = tmp_path / "mtg"
    (d / "digest/work").mkdir(parents=True)
    return d


@pytest.fixture
def work(root):
    return root / "digest/work"


class TestCaptions:
    @pytest.fixture
    def target(self):
        from digestlib.captions import captions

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
        from digestlib.captions import teams_docx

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
