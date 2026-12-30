import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml


class Page:
    """Playwright のページの代わり。evaluate は式の中身を見て、answers に渡した値を返す"""

    def __init__(self, log, answers):
        self.log, self.answers = log, answers

    def on(self, event, callback):
        callback(SimpleNamespace(text="hello"))

    def goto(self, url):
        self.log.append(("goto", url))

    def wait_for_function(self, expression, timeout):
        self.log.append(("wait", expression, timeout))

    def evaluate(self, expression):
        return next((v for k, v in self.answers.items() if k in expression), None)

    def screenshot(self, path, clip=None):
        Path(path).write_bytes(b"png")
        self.log.append(("screenshot", path, clip))

    def close(self):
        self.log.append(("close",))


@pytest.fixture
def meeting(tmp_path, monkeypatch):
    """digest/grareco.html と digest/work がある会議を作る関数。設定を渡すと Ep を返す"""
    from digestlib import common

    monkeypatch.delenv("DIGESTA_STYLES_PATH", raising=False)

    def make(settings=None, grareco=True):
        root = tmp_path / "proj/m1"
        (root / "digest/work").mkdir(parents=True)
        if grareco:
            (root / "digest/grareco.html").write_text("<body></body>", encoding="utf-8")
        mine = tmp_path / "proj/styles/mine"
        mine.mkdir(parents=True)
        (mine / "style.yaml").write_text("{}\n", encoding="utf-8")
        cfg = {"style": "mine", "styles_path": "styles", **(settings or {})}
        (root / "digesta.md").write_text("---\n" + yaml.safe_dump(cfg) + "---\n", encoding="utf-8")
        return common.Ep(root)

    return make


@pytest.fixture
def chromium(monkeypatch):
    """ブラウザの代わり。evaluate の答えを渡すと、ページの操作と開いたページの大きさを覚える辞書を返す"""
    from digestlib import image

    def fake(answers):
        calls = {"log": [], "pages": [], "sync": [], "split": []}
        playwright = SimpleNamespace(stop=lambda: calls["log"].append(("stop",)))
        b = SimpleNamespace(close=lambda: calls["log"].append(("browser close",)))

        def new_page(b, w, h, scale):
            calls["pages"].append((w, h, scale))
            return Page(calls["log"], answers)

        monkeypatch.setattr(image, "browser", lambda: (playwright, b, Page(calls["log"], answers)))
        monkeypatch.setattr(image, "new_page", new_page)
        monkeypatch.setattr(
            image, "sync_lib", lambda ep, with_episode: calls["sync"].append(with_episode)
        )
        calls["browser"] = b
        return calls

    return fake


class TestCmdImage:
    @pytest.fixture
    def target(self):
        from digestlib.image import cmd_image

        return cmd_image

    def test_dies_without_grareco_html(self, target, meeting):
        # arrange
        ep = meeting(grareco=False)

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace())

        # assert
        expected = (
            "エラー: digest/grareco.html(または grareco.mine.html)がない。"
            "digest/lib/grareco-base.html をコピーして書く"
        )
        assert str(e.value) == expected

    def test_writes_4k_and_1920_images_in_design_size(self, target, meeting, chromium):
        # arrange
        ep = meeting()
        calls = chromium({"offsetWidth": [1600, 900], "scrollWidth": [1600, 900]})

        # act
        target(ep, SimpleNamespace(split=False))

        # assert
        expected = {
            "pages": [(1600, 900, 2.4), (1600, 900, 1.2)],
            "images": [b"png", b"png"],
            "sync": [False],
            "url": ("goto", (ep.digest / "grareco.html").as_uri()),
            "end": [("browser close",), ("stop",)],
        }
        actual = {
            "pages": calls["pages"],
            "images": [ep.image("4k").read_bytes(), ep.image("1920").read_bytes()],
            "sync": calls["sync"],
            "url": calls["log"][0],
            "end": calls["log"][-2:],
        }
        assert expected == actual

    @pytest.mark.parametrize(
        ("scroll", "warning"),
        [
            ([1600, 900], []),
            (
                [1700, 900],
                [
                    "注意: 内容がはみ出している(本体 1600x900 に対して 1700x900)。文字量かサイズを調整する"
                ],
            ),
            (
                [1600, 950],
                [
                    "注意: 内容がはみ出している(本体 1600x900 に対して 1600x950)。文字量かサイズを調整する"
                ],
            ),
        ],
    )
    def test_prints_console_and_overflow_of_4k_page(
        self, target, meeting, chromium, capsys, scroll, warning
    ):
        # arrange
        ep = meeting()
        chromium({"offsetWidth": [1600, 900], "scrollWidth": scroll})

        # act
        target(ep, SimpleNamespace())

        # assert
        expected = [
            "  console: hello",
            *warning,
            f"出力: {ep.image('4k')}",
            f"出力: {ep.image('1920')}",
        ]
        assert capsys.readouterr().out.splitlines() == expected

    def test_splits_panels_when_asked(self, target, meeting, chromium, monkeypatch):
        # arrange
        from digestlib import image

        ep = meeting()
        calls = chromium({"offsetWidth": [1600, 900], "scrollWidth": [1600, 900]})
        monkeypatch.setattr(image, "split_panels", lambda *args: calls["split"].append(args))

        # act
        target(ep, SimpleNamespace(split=True))

        # assert
        expected = [(ep, calls["browser"], ep.digest / "grareco.html", 1600, 900)]
        assert calls["split"] == expected


class TestSplitPanels:
    @pytest.fixture
    def target(self):
        from digestlib.image import split_panels

        return split_panels

    @pytest.fixture
    def ffmpeg(self, monkeypatch):
        """ffmpeg の代わり。出力のファイルを書き、呼ばれたコマンドを覚える"""
        from digestlib import image

        cmds = []

        def run(cmd):
            cmds.append([str(c) for c in cmd])
            Path(cmd[-1]).write_bytes(Path(cmd[5]).read_bytes())
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(image, "run", run)
        return cmds

    @pytest.mark.parametrize(
        ("color", "expected"), [("rgb(250, 248, 240)", "0xfaf8f0"), (None, "white")]
    )
    def test_pads_tall_panel_to_16_9_with_page_background(
        self, target, meeting, chromium, ffmpeg, color, expected
    ):
        # arrange
        ep = meeting()
        ep.out.mkdir()
        calls = chromium(
            {"getBoundingClientRect": [[600, 30, 402, 852]], "getComputedStyle": color}
        )

        # act
        target(ep, calls["browser"], ep.digest / "grareco.html", 1600, 960)

        # assert
        tmp, dst = ep.work / "panel_1.png", ep.out / "m1_graphic_ch1.png"
        vf = f"pad=3200:1800:(ow-iw)/2:(oh-ih)/2:color={expected},scale=1920:1080"
        assert ffmpeg == [["ffmpeg", "-v", "error", "-y", "-i", str(tmp), "-vf", vf, str(dst)]]

    def test_writes_image_of_each_panel(self, target, meeting, chromium, ffmpeg, capsys):
        # arrange
        ep = meeting({"file_names": "ja"})
        ep.out.mkdir()
        calls = chromium({"getBoundingClientRect": [[0, 100, 912, 200], [1000, 600, 552, 270]]})

        # act
        target(ep, calls["browser"], ep.digest / "grareco.html", 1600, 900)

        # assert
        expected = {
            "pages": [(1600, 900, 2)],
            "clips": [
                {"x": 0, "y": 0, "width": 960.0, "height": 540.0},
                {"x": 976.0, "y": 566.25, "width": 600, "height": 333.75},
            ],
            "files": ["m1_グラレコ_章1.png", "m1_グラレコ_章2.png"],
            "work": [],
            "out": "分割: 2 枚 → m1_グラレコ_章1.png, m1_グラレコ_章2.png\n",
        }
        actual = {
            "pages": calls["pages"],
            "clips": [x[2] for x in calls["log"] if x[0] == "screenshot"],
            "files": sorted(p.name for p in ep.out.iterdir()),
            "work": sorted(p.name for p in ep.work.iterdir()),
            "out": capsys.readouterr().out,
        }
        assert expected == actual
