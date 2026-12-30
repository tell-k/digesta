import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

EPISODE = {"chapters": [{"color": "#215496"}]}
NORM = "format=gbrp,setsar=1,setpts=PTS-STARTPTS,fps=30,settb=1/30"


@pytest.fixture
def ep(tmp_path):
    """会議の代わり。digest / work / lib のフォルダと、スライドの雛形だけを持つ"""
    root = tmp_path.resolve()
    for name in ("digest", "work/narr", "work/seg", "work/frames", "lib"):
        (root / name).mkdir(parents=True)
    (root / "lib/slide.html").write_text("<html>", encoding="utf-8")
    return SimpleNamespace(
        digest=root / "digest",
        work=root / "work",
        lib=root / "lib",
        fps=30,
        cps=6.2,
        full=False,
        portrait=False,
        size=(1920, 1080),
        slide_size=(1344, 756),
        sub_x=960,
        line_width=28,
        full_pos="960,1000",
        cfg={"full_subs": False, "credit": True},
        paper="#fffdf7",
        ass_head="[sub]\n",
        full_ass_head="[full]\n",
    )


class TestSlideName:
    @pytest.fixture
    def target(self):
        from digestlib.slides import slide_name

        return slide_name

    @pytest.mark.parametrize(("s", "expected"), [(None, "t1-3"), (0, "t1-3.1")])
    def test_counts_from_one(self, target, s, expected):
        # act
        actual = target(1, 2, s)

        # assert
        assert actual == expected


class TestTopicSlides:
    @pytest.fixture
    def target(self):
        from digestlib.slides import topic_slides

        return topic_slides

    @pytest.mark.parametrize(
        ("topic", "expected"),
        [
            ({"slides": [{"kind": "text"}, "壊れた行"]}, [(0, {"kind": "text"}), (1, {})]),
            ({"slide": {"kind": "shot"}}, [(None, {"kind": "shot"})]),
            ({"clips": []}, []),
        ],
    )
    def test_returns_slides_with_numbers(self, target, topic, expected):
        # act
        actual = target(topic)

        # assert
        assert actual == expected


class TestSlideSegName:
    @pytest.fixture
    def target(self):
        from digestlib.slides import slide_seg_name

        return slide_seg_name

    @pytest.mark.parametrize(("s", "expected"), [(None, "t12"), (0, "t12_0")])
    def test_adds_slide_number_only_for_slides(self, target, s, expected):
        # act
        actual = target(1, 2, s)

        # assert
        assert actual == expected


class TestSlideTiming:
    @pytest.fixture
    def target(self, monkeypatch):
        from digestlib import slides

        monkeypatch.setattr(slides, "dur_of", lambda p: 5.0)
        return slides.slide_timing

    @pytest.mark.parametrize(
        ("narr", "wav", "edge", "sec", "expected"),
        [
            ({"t1-1": "あ" * 62}, False, True, None, (0.4, 10.0, 11.2)),
            ({"t1-1": "あ" * 62}, True, False, None, (0.25, 5.0, 5.7)),
            ({}, True, False, None, (0.25, 4.0, 4.7)),
            ({"t1-1": "あ" * 62}, True, True, 3.0, (0.4, 3.0, 4.2)),
        ],
    )
    def test_returns_lead_voice_and_total(self, target, ep, narr, wav, edge, sec, expected):
        # arrange
        if wav:
            (ep.work / "narr/t1-1.wav").write_bytes(b"wav")

        # act
        actual = target(ep, "t1-1", narr, edge, edge, sec)

        # assert
        assert actual == pytest.approx(expected)


class TestSubLines:
    @pytest.fixture
    def target(self):
        from digestlib.slides import sub_lines

        return sub_lines

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("", []),
            ("はい。いいえ!", ["はい。", "いいえ!"]),
            ("あいうえおか", ["あいう\\Nえおか"]),
            ("（" * 9, ["（（（（", "（（（（", "（"]),
        ],
    )
    def test_splits_into_two_line_units(self, target, text, expected):
        # act
        actual = target(text, 4)

        # assert
        assert actual == expected


class TestRenderSlide:
    @pytest.fixture
    def browser(self, monkeypatch):
        """ブラウザの代わり。開いたページと撮影の呼び出しを控え、本物と同じ場所に画像を書く"""
        from digestlib import slides

        class Page:
            def __init__(self):
                self.urls, self.closed = [], False

            def goto(self, url):
                self.urls.append(url)

            def wait_for_function(self, expr):
                self.waited = expr

            def evaluate(self, js):
                return state.answers.pop(0)

            def screenshot(self, path):
                Path(path).write_bytes(b"png")

            def close(self):
                self.closed = True

        def new_page(b, w=1920, h=1080, scale=1, **kw):
            state.pages.append(Page())
            return state.pages[-1]

        def capture_html(ep, browser, url, fd, d, clock=False, alpha=False, still=False):
            state.captures.append((url, d, clock, still))
            (fd / "00000.jpg").write_bytes(b"jpg")

        def capture_seq(ep, pg, fd, d, check=False, clock=False, alpha=False, still=False):
            state.captures.append((d, check, still))
            (fd / "00000.jpg").write_bytes(b"jpg")
            return state.issues

        state = SimpleNamespace(pages=[], captures=[], issues=[], answers=[])
        monkeypatch.setattr(slides, "new_page", new_page)
        monkeypatch.setattr(slides, "capture_html", capture_html)
        monkeypatch.setattr(slides, "capture_seq", capture_seq)
        return state

    @pytest.fixture
    def target(self, ep, browser):
        from digestlib.slides import render_slide

        def call(s, sl, force=False, **kw):
            return render_slide(
                ep, "browser", EPISODE, 1, 0, s, sl, 5.0, "lib", ep.work / "frames", force, **kw
            )

        return call

    @pytest.fixture
    def html(self, ep):
        """digest に置いた HTML のスライド"""
        (ep.digest / "anim.html").write_text("<p>", encoding="utf-8")
        return {"kind": "html", "html": "anim.html", "clock": True}

    def test_captures_html_slide(self, target, ep, browser, html):
        # act
        vis, _ = target(None, html, still=True)

        # assert
        fd = ep.work / "frames/html_1_0"
        assert (vis, browser.captures, sorted(f.name for f in fd.iterdir())) == (
            ("seq", fd),
            [((ep.digest / "anim.html").as_uri() + "#ch=1&topic=0&nd=5.00", 5.0, True, True)],
            ["00000.jpg", "done", "done.key"],
        )

    def test_recaptures_html_slide_when_forced(self, target, ep, browser, html):
        # arrange
        target(1, html)
        stale = ep.work / "frames/html_1_0_1/stale.jpg"
        stale.write_bytes(b"jpg")

        # act
        target(1, html, force=True)

        # assert
        assert (stale.exists(), [c[0].split("#")[1] for c in browser.captures]) == (
            False,
            ["ch=1&topic=0&s=1&nd=5.00"] * 2,
        )

    def test_reuses_frames_of_same_html_slide(self, target, browser, html):
        # arrange
        first = target(None, html)

        # act
        actual = target(None, html)

        # assert
        assert (actual, len(browser.captures)) == (first, 1)

    def test_captures_diagram_and_prints_issues(self, target, ep, browser, capsys):
        # arrange
        browser.issues = ["文字がはみ出している"]

        # act
        vis, _ = target(None, {"kind": "flow"}, say="要点 です")

        # assert
        page = browser.pages[0]
        assert (vis, page.urls, page.closed, browser.captures, capsys.readouterr().out) == (
            ("seq", ep.work / "frames/diagram_1_0"),
            [
                (ep.lib / "slide.html").as_uri()
                + "#ch=1&topic=0&nd=5.00&lead=0.40&voice=4.00"
                + "&say=%E8%A6%81%E7%82%B9%20%E3%81%A7%E3%81%99"
            ],
            True,
            [(5.0, True, False)],
            "警告: 本編 1-1 の図解(flow): 文字がはみ出している\n",
        )

    def test_reuses_diagram_of_same_input(self, target, ep, browser):
        # arrange
        first = target(None, {"kind": "flow"})

        # act
        actual = target(None, {"kind": "flow"})

        # assert
        assert (actual, len(browser.captures)) == (first, 1)

    def test_recaptures_marks_diagram_when_forced(self, target, ep, browser):
        # arrange
        sl = {"kind": "marks", "marks": {"image": "media/a.png"}}
        target(1, sl, voice=2.0)
        stale = ep.work / "frames/diagram_1_0_1/stale.jpg"
        stale.write_bytes(b"jpg")

        # act
        target(1, sl, force=True, voice=2.0)

        # assert
        assert (stale.exists(), [p.urls[0].split("&voice=")[1] for p in browser.pages]) == (
            False,
            ["2.00&say="] * 2,
        )

    @pytest.mark.parametrize(
        ("answer", "expected"),
        [
            ([1, False], ""),
            (
                [1, True],
                "警告: 本編 1-1.2 のスライド(text): 文字を縮めても入りきっていない(箇条を減らす)\n",
            ),
            (
                [0.5, False],
                (
                    "警告: 本編 1-1.2 のスライド(text): "
                    "文字を 0.50 倍に縮めている(箇条を減らすか、2 枚に分ける)\n"
                ),
            ),
        ],
    )
    def test_shoots_still_and_warns_shrunk_text(
        self, target, ep, browser, capsys, answer, expected
    ):
        # arrange
        browser.answers = [answer]

        # act
        vis, _ = target(1, {"points": ["a"]})

        # assert
        png = ep.work / "frames/slide_1_0_1.png"
        page = browser.pages[0]
        assert (vis, png.read_bytes(), page.urls, page.closed, capsys.readouterr().out) == (
            ("still", png),
            b"png",
            [(ep.lib / "slide.html").as_uri() + "#ch=1&topic=0&s=1"],
            True,
            expected,
        )

    def test_keeps_gif_position_and_reuses_still(self, target, ep, browser):
        # arrange
        sl = {"kind": "image", "image": "media/a.GIF"}
        browser.answers = [[1, False], [10, 20, 300, 200]]
        target(None, sl)

        # act
        vis, _ = target(None, sl)

        # assert
        png = ep.work / "frames/slide_1_0.png"
        assert (vis, len(browser.pages)) == (
            ("gif", png, ep.digest / "media/a.GIF", [10, 20, 300, 200]),
            1,
        )


class TestBuildSlideSeg:
    @pytest.fixture
    def ffmpeg(self, monkeypatch, tmp_path):
        """ffmpeg と ffprobe の代わり。呼ばれたコマンドを控え、出力のファイルを書く"""
        from digestlib import edit, slides

        calls = []

        def fake(cmd, cwd=None):
            calls.append(SimpleNamespace(cmd=cmd, cwd=cwd))
            Path(cmd[-1]).write_bytes(b"mkv")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(edit, "run", fake)
        monkeypatch.setattr(slides, "dur_of", lambda p: 3.0)
        monkeypatch.setattr(slides, "FONT_CACHE", tmp_path / "fonts")
        return calls

    @pytest.fixture
    def frame(self, ep):
        """枠の画像。隣に、枠を作った入力のハッシュ(.key)を置く"""
        path = ep.work / "frame_1_0.png"
        path.write_bytes(b"png")
        Path(str(path) + ".key").write_text("framekey", encoding="utf-8")
        return path

    @pytest.fixture
    def target(self, ep, ffmpeg):
        from digestlib.slides import build_slide_seg

        def call(s, frame, vis, narr, first, last, topic):
            seg = ep.work / "seg"
            returned = build_slide_seg(
                ep, 1, 0, s, frame, vis, "vkey", seg, narr, first, last, False, topic
            )
            cmd = ffmpeg[-1].cmd
            at = cmd.index("-filter_complex")
            name = "t10" if s is None else f"t10_{s}"
            return {
                "returned": returned,
                "ass": (seg / f"{name}.ass").read_text(encoding="utf-8").splitlines(),
                "inputs": [str(x) for x in cmd[4:at]],
                "filters": cmd[at + 1].split(";"),
                "out": (cmd[cmd.index("[a]") + 2], cmd[-1], ffmpeg[-1].cwd, len(ffmpeg)),
            }

        return call

    def test_builds_framed_gif_slide_with_voice(self, target, ep, frame, tmp_path):
        # arrange
        from digestlib.common import TOYUV

        wav = ep.work / "narr/t1-1.wav"
        wav.write_bytes(b"wav")
        png, gif = ep.work / "frames/slide_1_0.png", ep.digest / "media/a.gif"
        vis = ("gif", png, gif, [10, 20, 300, 200])
        narr = {"t1-1": "こんにちは。みなさん。"}
        topic = {"in": {"type": "fade", "d": 0.5}, "out": {"type": "cut"}}

        # act
        actual = target(None, frame, vis, narr, True, False, topic)

        # assert
        assert actual == {
            "returned": (pytest.approx(3.85), True),
            "ass": [
                "[sub]",
                "Dialogue: 0,0:00:00.40,0:00:02.04,Sub,,0,0,0,,{\\pos(960,972)}こんにちは。",
                "Dialogue: 0,0:00:02.04,0:00:03.40,Sub,,0,0,0,,{\\pos(960,972)}みなさん。",
            ],
            "inputs": ["-loop", "1", "-framerate", "30", "-t", "3.850", "-i", str(png)]
            + ["-i", str(wav), "-i", str(frame)]
            + ["-ignore_loop", "0", "-t", "3.850", "-i", str(gif)],
            "filters": [
                "[3:v]fps=30,scale=300:200:flags=lanczos,format=rgba[g]",
                "[0:v]scale=1344:756:flags=lanczos,format=gbrp,fps=30[bg]",
                f"[bg][g]overlay=10:20:format=gbrp:eof_action=repeat,{NORM}[content]",
                f"color=c=#fffdf7:s=1344x756:r=30:d=0.5,{NORM}[paper]",
                (
                    "[paper][content]xfade=transition=fade:duration=0.5:offset=0"
                    ",tpad=stop_mode=clone:stop_duration=3.85,trim=duration=3.85"
                    ",fade=t=out:st=3.650:d=0.2:color=#fffdf7"
                    ",pad=1920:1080:44:104:color=#fffdf7[pv]"
                ),
                (
                    "[pv][2:v]overlay=0:0:format=gbrp,format=rgb24,"
                    f"subtitles=seg/t10.ass:fontsdir={tmp_path / 'fonts'},format=rgb24,{TOYUV}[v]"
                ),
                (
                    "[1:a]aresample=48000,loudnorm=I=-17:TP=-1.5:LRA=11,aresample=48000,"
                    "asetpts=N/SR/TB,adelay=400:all=1,apad[a]"
                ),
            ],
            "out": ("3.850", ep.work / "seg/t10.mkv", ep.work, 1),
        }

    def test_builds_full_gif_slide_without_voice(self, target, ep, tmp_path):
        # arrange
        from digestlib.common import TOYUV

        ep.full = True
        png, gif = ep.work / "frames/slide_1_0_1.png", ep.digest / "media/a.gif"
        vis = ("gif", png, gif, [10, 20, 300, 200])

        # act
        actual = target(1, None, vis, {"t1-1.2": "字幕にしない原稿"}, False, True, {})

        # assert
        assert actual == {
            "returned": (pytest.approx(5.05), True),
            "ass": ["[full]"],
            "inputs": ["-loop", "1", "-framerate", "30", "-t", "5.050", "-i", str(png)]
            + ["-f", "lavfi", "-t", "5.050", "-i", "anullsrc=r=48000:cl=stereo"]
            + ["-ignore_loop", "0", "-t", "5.050", "-i", str(gif)],
            "filters": [
                "[2:v]fps=30,scale=429:286:flags=lanczos,format=rgba[g]",
                "[0:v]scale=1920:1080:flags=lanczos,format=gbrp,fps=30[bg]",
                (
                    "[bg][g]overlay=14:29:format=gbrp:eof_action=repeat"
                    ",fade=t=in:st=0:d=0.2:color=#fffdf7,format=rgb24,"
                    f"subtitles=seg/t10_1.ass:fontsdir={tmp_path / 'fonts'},format=rgb24,"
                    f"fade=t=out:st=4.750:d=0.3:color=#fffdf7,{TOYUV}[v]"
                ),
                "[1:a]anull[a]",
            ],
            "out": ("5.050", ep.work / "seg/t10_1.mkv", ep.work, 1),
        }

    def test_builds_full_animated_slide_with_subs(self, target, ep):
        # arrange
        ep.full = True
        ep.cfg = {"full_subs": True}
        fd = ep.work / "frames/diagram_1_0"

        # act
        actual = target(None, None, ("seq", fd), {"t1-1": "要点です。"}, True, True, {})

        # assert
        video = actual["filters"][0].split(",format=rgb24")[0]
        assert (actual["ass"], actual["inputs"][:4], video) == (
            [
                "[full]",
                "Dialogue: 0,0:00:00.40,0:00:04.40,Full,,0,0,0,,{\\pos(960,1000)}要点です。",
            ],
            ["-framerate", "30", "-i", str(fd / "%05d.jpg")],
            (
                "[0:v]scale=1920:1080:in_color_matrix=bt601:in_range=pc:out_range=pc"
                ":flags=lanczos,format=gbrp,fps=30"
                ",tpad=stop_mode=clone:stop_duration=5.200,trim=duration=5.200"
            ),
        )

    def test_reuses_segment_built_from_same_input(self, target, ep, frame):
        # arrange
        vis = ("still", ep.work / "frames/slide_1_0.png")
        first = target(None, frame, vis, {}, True, True, {})

        # act
        actual = target(None, frame, vis, {}, True, True, {})

        # assert
        assert (
            first["filters"][0],
            first["returned"],
            actual["returned"],
            actual["out"][3],
        ) == (
            (
                "[0:v]scale=1344:756:flags=lanczos,format=gbrp,fps=30"
                ",pad=1920:1080:44:104:color=#fffdf7[pv]"
            ),
            (pytest.approx(5.2), True),
            (3.0, False),
            1,
        )


class TestCardSubPos:
    @pytest.fixture
    def target(self):
        from digestlib.slides import card_sub_pos

        return card_sub_pos

    @pytest.mark.parametrize(
        ("name", "credit", "expected"),
        [("outro", True, "960,975"), ("outro", False, "960,1000"), ("opening", True, "960,1000")],
    )
    def test_raises_subs_above_credit_on_outro(self, target, ep, name, credit, expected):
        # arrange
        ep.cfg = {"credit": credit}

        # act
        actual = target(ep, name)

        # assert
        assert actual == expected
