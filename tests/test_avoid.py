import pytest
from PIL import Image

WIDE = (1920, 1080)


class TestInk:
    @pytest.fixture
    def target(self, tmp_path):
        """板の範囲(100x100 の画面のピクセル)を 1 コマずつ描き、毎秒 10 コマとして測る"""
        from digestlib.avoid import ink

        def call(boxes, alpha=255):
            for i, box in enumerate(boxes):
                im = Image.new("RGBA", (100, 100))
                if box:
                    im.paste((0, 0, 0, alpha), box)
                im.save(tmp_path / f"{i:05d}.png")
            return ink(tmp_path, 10)

        return call

    def test_joins_middle_and_end(self, target):
        # arrange
        entering, typed, full, leaving = (0, 0, 9, 9), (20, 40, 50, 60), (20, 40, 80, 60), None

        # act
        actual = target([entering] * 9 + [typed] * 3 + [full] * 5 + [leaving] * 3)

        # assert
        assert actual == (0.2, 0.4, 0.8, 0.6)

    def test_ignores_soft_shadow(self, target):
        # act
        actual = target([(20, 40, 50, 60)], alpha=40)

        # assert
        assert actual is None


class TestOnScreen:
    @pytest.fixture
    def target(self):
        from digestlib.avoid import on_screen

        return on_screen

    @pytest.mark.parametrize(
        ("face", "crop", "expected"),
        [
            pytest.param((640, 180, 128, 72), "full", (0.5, 0.25, 0.6, 0.35), id="画面全体"),
            pytest.param((640, 180, 64, 36), "640:360:640:180", (0, 0, 0.1, 0.1), id="切り抜き"),
            pytest.param((360, 0, 72, 72), "720:720:0:0", (0.5, 0, 0.55625, 0.1), id="左右の余白"),
            pytest.param((0, 180, 128, 36), "1280:360:0:180", (0, 0.25, 0.1, 0.3), id="上下の余白"),
            pytest.param((0, 180, 64, 36), "640:360:640:180", None, id="切り抜きの外"),
        ],
    )
    def test_maps_face_of_recording(self, target, face, crop, expected):
        # act
        actual = target(face, crop, (1280, 720), WIDE)

        # assert
        assert actual == (pytest.approx(expected) if expected else None)


class TestNudge:
    @pytest.fixture
    def target(self):
        from digestlib.avoid import nudge

        return nudge

    @pytest.mark.parametrize(
        ("box", "lead", "rest", "expected"),
        [
            pytest.param((0.2, 0.6, 0.8, 0.7), (0.4, 0.2, 0.5, 0.5), [], (0, 0), id="重ならない"),
            pytest.param(
                (0.2, 0.6, 0.8, 0.7),
                (0.4, 0.2, 0.5, 0.5),
                [(0.6, 0.6, 0.7, 0.7)],
                (0, 0),
                id="ほかの人だけに重なるなら動かさない",
            ),
            pytest.param((0.2, 0.4, 0.8, 0.5), (0.4, 0.2, 0.5, 0.5), [], (0, 0.12), id="顎の下へ"),
            pytest.param(
                (0.2, 0.4, 0.8, 0.5), (0.4, 0.45, 0.5, 0.75), [], (0, -0.17), id="髪の上へ"
            ),
            pytest.param(
                (0.2, 0.4, 0.8, 0.5),
                (0.4, 0.2, 0.5, 0.5),
                [(0.55, 0.55, 0.8, 0.65)],
                (0, 0.25),
                id="少し足せば、ほかの人も避けられる",
            ),
            pytest.param(
                (0.3, 0.4, 0.6, 0.5),
                (0.3, 0, 0.5, 0.9),
                [],
                (0.21, 0),
                id="縦に空きがなければ横へ",
            ),
        ],
    )
    def test_moves_to_nearest_free_place(self, target, box, lead, rest, expected):
        # act
        by, hidden = target(box, [lead], rest, 0.83)

        # assert
        assert (by, hidden) == (pytest.approx(expected), False)

    def test_tells_when_face_stays_hidden(self, target):
        # act
        _, hidden = target((0.02, 0.1, 0.98, 0.6), [(0.1, 0.1, 0.9, 0.9)], [], 0.83)

        # assert
        assert hidden is True
