import io
import sys
from types import SimpleNamespace as NS

import numpy as np
import pytest

FPS = 4  # 顔は 2 コマごとに調べる


class FakeFinder:
    """YuNet の代わり。明るさ 100 のコマにだけ、小さい顔と大きい顔を 1 つずつ見つける"""

    def detect(self, image):
        small, large = [10, 1, 20, 30, 0.9], [100.4, 2, 50, 60, 0.9]
        return 1, np.array([small, large]) if image[0, 0, 0] == 100 else None


# OpenCV は faces.py だけの依存なので、テストでは入れない。色の分布の代わりに、コマの明るさを比べる
CV2 = NS(
    HISTCMP_BHATTACHARYYA=3,
    NORM_L1=2,
    calcHist=lambda images, *a: images[0].mean() / 255,
    normalize=lambda h, *a: h,
    compareHist=lambda a, b, method: abs(a - b),
    resize=lambda image, size: image,
    FaceDetectorYN=NS(create=lambda *a: FakeFinder()),
)


class TestScan:
    @pytest.fixture
    def target(self, monkeypatch):
        """明るさのリストを、1920x4 の録画の 10 秒からのコマとして調べる"""
        monkeypatch.setitem(sys.modules, "cv2", CV2)
        from faces import scan

        def call(shades, code=0):
            raw = b"".join(bytes([x]) * (960 * 2 * 3) for x in shades)
            pipe = NS(stdout=io.BytesIO(raw), wait=lambda: code)
            monkeypatch.setattr("subprocess.check_output", lambda *a, **kw: "1920,4\n")
            monkeypatch.setattr("subprocess.Popen", lambda *a, **kw: pipe)
            return scan("rec.mp4", 10, 10 + len(shades) / FPS, FPS)

        return call

    def test_finds_faces_twice_a_second_and_after_cut(self, target):
        # act
        actual = target([100, 100, 100, 250, 250])

        # assert
        faces = [[201, 4, 100, 120], [20, 2, 40, 60]]
        expected = {
            "cuts": [10.75],
            "faces": [[10, faces], [10.5, faces], [10.75, []], [11, []]],
        }
        assert actual == expected

    @pytest.mark.parametrize(
        ("shades", "expected"),
        [
            pytest.param([0, 0, 250, 0, 0, 0, 0], [], id="閃光は数コマで戻る"),
            pytest.param([0] * 6 + [60] * 6 + [0] * 6, [11.5, 13], id="変わったまま続けば別の場面"),
            pytest.param([0, 14, 28, 42, 56, 70, 84], [], id="ゆっくり変わるフェード"),
        ],
    )
    def test_tells_cut_from_flash(self, target, shades, expected):
        # act
        actual = target(shades)

        # assert
        assert actual["cuts"] == expected

    def test_dies_when_ffmpeg_fails(self, target):
        # act
        with pytest.raises(SystemExit) as e:
            target([0], code=1)

        # assert
        assert "ffmpeg が録画を読めなかった" in str(e.value)
