import json
from types import SimpleNamespace

import pytest
from PIL import Image

BIG = b"\0" * 100_001  # 取得済みとみなされる大きさのフォント


@pytest.fixture
def mod():
    from digestlib import prepare

    return prepare


@pytest.fixture
def cache(monkeypatch, mod, tmp_path):
    """フォントのキャッシュを tmp_path に向ける"""
    monkeypatch.setattr(mod, "FONT_CACHE", tmp_path / "fonts")
    (tmp_path / "fonts").mkdir()
    return tmp_path / "fonts"


@pytest.fixture
def ep(tmp_path):
    """会議の代わり。フォルダとスタイルだけを持つ"""
    root = tmp_path / "project/meeting"
    (root / "digest/work").mkdir(parents=True)
    style = tmp_path / "style"
    style.mkdir()
    (style / "style.yaml").write_text("accent: red\n", encoding="utf-8")
    return SimpleNamespace(
        root=root,
        digest=root / "digest",
        work=root / "digest/work",
        lib=root / "digest/lib",
        out=root / "output",
        digesta_local=root / "digesta.md",
        digesta=root.parent / "digesta.md",
        video=root / "rec.mp4",
        style_dir=style,
        style={"accent": "red"},
        cfg={"style": "doodle", "minutes_format": "md"},
        fonts={},
        portrait=False,
        size=(1080, 1920),
        episode=lambda: {"label": "第1回"},
        need_digest=lambda: None,
        doc=lambda kind, ext: root / "output" / f"{kind}.{ext}",
        media=lambda kinds, required: None,
    )


@pytest.fixture
def run(monkeypatch, mod):
    """run() の代わり。呼ばれたコマンドをためる。write を渡すと、最後の引数のファイルを書く"""

    def fake(write=None):
        calls = []

        def run(cmd, cwd=None):
            calls.append(cmd)
            if write:
                write(cmd[-1])

        monkeypatch.setattr(mod, "run", run)
        monkeypatch.setattr(
            "digestlib.common.run", run
        )  # フレームを抜く ffmpeg は common.grab_frame が呼ぶ
        return calls

    return fake


@pytest.fixture
def pandoc(monkeypatch, mod):
    """pandoc が入っているかどうかを決める"""
    return lambda path: monkeypatch.setattr(mod.shutil, "which", lambda name: path)


class TestFontPath:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import font_path

        return font_path

    def test_returns_path_in_cache(self, target, cache):
        # act
        actual = target("NotoSansJP[wght].ttf")

        # assert
        assert actual == cache / "NotoSansJP[wght].ttf"

    @pytest.mark.parametrize("name", ["../evil.ttf", "a.woff2", None])
    def test_dies_on_unsafe_name(self, target, cache, name):
        # act
        with pytest.raises(SystemExit) as e:
            target(name)

        # assert
        assert "フォントのファイル名が正しくない" in str(e.value)


class TestFetchFont:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import fetch_font

        return fetch_font

    @pytest.fixture
    def download(self, monkeypatch, mod):
        """urlretrieve の代わり。answers の順に、例外を送出するか、その中身のファイルを書く"""

        def fake(*answers):
            urls = []

            def urlretrieve(url, path):
                urls.append(url)
                answer = answers[len(urls) - 1]
                if isinstance(answer, Exception):
                    raise answer
                path.write_bytes(answer)

            monkeypatch.setattr(mod.urllib.request, "urlretrieve", urlretrieve)
            return urls

        return fake

    def test_uses_cached_font(self, target, cache, download):
        # arrange
        (cache / "a.ttf").write_bytes(BIG)
        urls = download()

        # act
        actual = target("notosansjp", "a.ttf")

        # assert
        assert (actual, urls) == (cache / "a.ttf", [])

    def test_retries_download(self, target, cache, download):
        # arrange
        urls = download(OSError("timeout"), BIG)

        # act
        actual = target("notosansjp", "A[wght].ttf")

        # assert
        url = "https://raw.githubusercontent.com/google/fonts/main/ofl/notosansjp/A%5Bwght%5D.ttf"
        assert (actual, urls) == (cache / "A[wght].ttf", [url, url])

    def test_dies_after_three_failures(self, target, cache, download):
        # arrange
        urls = download(b"404", b"404", b"404")

        # act
        with pytest.raises(SystemExit) as e:
            target("notosansjp", "a.ttf")

        # assert
        assert (str(e.value), len(urls)) == ("エラー: フォントを取得できない: a.ttf", 3)

    def test_dies_on_unsafe_folder(self, target, cache):
        # act
        with pytest.raises(SystemExit) as e:
            target("../ofl", "a.ttf")

        # assert
        assert "フォントのフォルダ名が正しくない" in str(e.value)


class TestInstanceFont:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import instance_font

        return instance_font

    @pytest.fixture
    def variable(self, tmp_path):
        """太さの軸(100〜900)を持つ、1 文字だけの可変フォント"""
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen
        from fontTools.ttLib.tables.TupleVariation import TupleVariation

        pen = TTGlyphPen(None)
        pen.moveTo((0, 0))
        pen.lineTo((0, 500))
        pen.lineTo((500, 500))
        pen.closePath()
        fb = FontBuilder(1000, isTTF=True)
        fb.setupGlyphOrder([".notdef", "A"])
        fb.setupCharacterMap({65: "A"})
        fb.setupGlyf({".notdef": TTGlyphPen(None).glyph(), "A": pen.glyph()})
        fb.setupHorizontalMetrics({".notdef": (600, 0), "A": (600, 0)})
        fb.setupHorizontalHeader(ascent=800, descent=-200)
        fb.setupNameTable({"familyName": "Var", "styleName": "Regular"})
        fb.setupOS2()
        fb.setupPost()
        fb.setupFvar([("wght", 100, 400, 900, "Weight")], [])
        bolder = [(0, 0), (0, 0), (100, 0), (0, 0), (0, 0), (0, 0), (0, 0)]
        fb.setupGvar({".notdef": [], "A": [TupleVariation({"wght": (0, 1, 1)}, bolder)]})
        src = tmp_path / "Var[wght].ttf"
        fb.save(src)
        return src

    @pytest.mark.parametrize(
        ("weight", "expected"),
        [
            (700, ("Noto Sans", "Bold", "Noto Sans Bold", "NotoSans-Bold", 700, 1, False)),
            (
                "500",
                (
                    "Noto Sans Medium",
                    "Regular",
                    "Noto Sans Medium",
                    "NotoSans-Medium",
                    500,
                    0,
                    False,
                ),
            ),
        ],
    )
    def test_makes_static_font_of_weight(self, target, variable, tmp_path, weight, expected):
        # arrange
        from fontTools.ttLib import TTFont

        dst = tmp_path / "static.ttf"

        # act
        target(variable, dst, "Noto Sans", weight)

        # assert
        f = TTFont(dst)
        actual = (
            *(f["name"].getDebugName(i) for i in (1, 2, 4, 6)),
            f["OS/2"].usWeightClass,
            f["head"].macStyle,
            "fvar" in f,
        )
        assert expected == actual


class TestEnsureFonts:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import ensure_fonts

        return ensure_fonts

    def test_fetches_missing_fonts(self, target, monkeypatch, mod, tmp_path):
        # arrange
        cache = tmp_path / "new/fonts"
        monkeypatch.setattr(mod, "FONT_CACHE", cache)
        cache.mkdir(parents=True)
        (cache / "cached.ttf").write_bytes(BIG)
        calls = []
        monkeypatch.setattr(
            mod, "fetch_font", lambda gdir, fn: calls.append(("fetch", gdir, fn)) or cache / fn
        )
        monkeypatch.setattr(mod, "instance_font", lambda *a: calls.append(("instance", *a)))

        # act
        target(
            {
                "cached.ttf": ["cached", "Cached", 400],
                "static.ttf": ["notosansjp", "Noto Sans JP", 400],
                "bold.ttf": ["mplus", "M PLUS", 700, "MPLUS[wght].ttf"],
            }
        )

        # assert
        expected = [
            ("fetch", "notosansjp", "static.ttf"),
            ("fetch", "mplus", "MPLUS[wght].ttf"),
            ("instance", cache / "MPLUS[wght].ttf", cache / "bold.ttf", "M PLUS", 700),
        ]
        assert expected == calls


class TestSyncLib:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import sync_lib

        return sync_lib

    def test_fills_lib_with_style_and_shared_assets(self, target, ep, cache):
        # arrange
        (cache / "a.ttf").write_bytes(BIG)
        ep.fonts = {"a.ttf": ["notosansjp", "Noto Sans JP", 400]}
        (ep.style_dir / "cards.html").write_text("<p>cards", encoding="utf-8")
        ep.lib.mkdir()
        (ep.lib / "old-style.css").write_text("old", encoding="utf-8")
        (ep.lib / "fonts.css").write_text("old", encoding="utf-8")

        # act
        actual = target(ep)

        # assert
        expected = (
            [
                "cards.html",
                "diagram.js",
                "fonts.css",
                "icons.js",
                "overlay.html",
                "slide.html",
                "style.yaml",
                "transition.html",
            ],
            (
                '@font-face{font-family:"Noto Sans JP";font-weight:400;'
                f'src:url("{(cache / "a.ttf").as_uri()}")}}\n'
            ),
            (ep.digest / "icons.js").read_bytes(),
            20,
        )
        actual = (
            sorted(f.name for f in ep.lib.iterdir()),
            (ep.lib / "fonts.css").read_text(encoding="utf-8"),
            (ep.lib / "icons.js").read_bytes(),
            len(actual),
        )
        assert expected == actual

    def test_keeps_hash_when_nothing_changed_in_portrait(self, target, ep, cache):
        # arrange
        ep.portrait = True
        (ep.style_dir / "slide.html").write_text("<style></style>", encoding="utf-8")
        (ep.style_dir / "overlay.html").write_text("<p>overlay", encoding="utf-8")
        (ep.digest / "icons.js").write_text("// mine\n", encoding="utf-8")
        (ep.digest / "episode.yaml").write_text("label: 第1回\n", encoding="utf-8")

        # act
        first = target(ep)
        second = target(ep)

        # assert
        expected = (
            True,
            'const EP = {\n "label": "第1回"\n};\n',
            "<p>overlay",
            "// mine\n",
            (True, False),
            True,
        )
        diagram = (ep.lib / "diagram.js").read_text(encoding="utf-8")
        actual = (
            first == second,
            (ep.lib / "episode.js").read_text(encoding="utf-8"),
            (ep.lib / "overlay.html").read_text(encoding="utf-8"),
            (ep.lib / "icons.js").read_text(encoding="utf-8"),
            ("r.bottom > innerHeight" in diagram, "r.bottom > 756" in diagram),
            (ep.lib / "cards.html").exists(),
        )
        assert expected == actual


class TestEpSlice:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import ep_slice

        return ep_slice

    @pytest.mark.parametrize(
        ("kind", "ch", "expected"),
        [
            (
                "frame",
                1,
                [
                    ["定例", 12, "社内"],
                    [[1, "導入", "山田", "はじめに", "red"]],
                    {
                        "who": "山田",
                        "title": "はじめに",
                        "sub": None,
                        "color": "red",
                        "face": None,
                        "deco": None,
                        "topics": None,
                        "char": None,
                    },
                ],
            ),
            (
                "opening",
                None,
                [
                    ["定例", 12, "社内"],
                    "勉強会",
                    "2026-01-01",
                    "こんにちは",
                    [[1, "山田", "はじめに", "red", None, None, None]],
                ],
            ),
            (
                "chapter",
                1,
                [
                    [["定例", 12, "社内"], "勉強会"],
                    {
                        "n": 1,
                        "who": "山田",
                        "title": "はじめに",
                        "sub": None,
                        "sub_card": None,
                        "color": "red",
                        "face": None,
                        "deco": None,
                        "char": None,
                    },
                ],
            ),
            (
                "recap",
                1,
                [
                    [["定例", 12, "社内"], "勉強会"],
                    {
                        "n": 1,
                        "who": "山田",
                        "color": "red",
                        "face": None,
                        "deco": None,
                        "recap": ["要点"],
                        "recap_title": None,
                        "char": None,
                    },
                ],
            ),
            ("ending", None, [[["定例", 12, "社内"], "勉強会"], "おわり"]),
            ("outro", None, [[["定例", 12, "社内"], "勉強会"], "また次回", "ナレーション"]),
        ],
    )
    def test_picks_items_used_by_card(self, target, kind, ch, expected):
        # arrange
        e = {
            "label": "定例",
            "number": 12,
            "badge": "社内",
            "series": "勉強会",
            "date": "2026-01-01",
            "opening_bubble": "こんにちは",
            "ending": "おわり",
            "outro": "また次回",
            "credit": "ナレーション",
            "chapters": [
                {
                    "n": 1,
                    "short": "導入",
                    "who": "山田",
                    "title": "はじめに",
                    "color": "red",
                    "recap": ["要点"],
                }
            ],
        }

        # act
        actual = target(e, kind, ch)

        # assert
        assert actual == expected


class TestCmdInit:
    @pytest.fixture
    def steps(self, monkeypatch, mod):
        """sync_lib と import_transcripts の代わり。呼ばれた順をためる"""
        steps = []
        monkeypatch.setattr(
            mod, "sync_lib", lambda ep, with_episode: steps.append(("sync_lib", with_episode))
        )
        monkeypatch.setattr(mod, "import_transcripts", lambda ep: steps.append("transcripts"))
        return steps

    @pytest.fixture
    def recording(self, monkeypatch, mod, ep):
        """録画があることにする。ffprobe は streams を答える"""

        def fake(name, streams):
            ep.media = lambda kinds, required: ep.root / name
            info = {"format": {"duration": "125.5"}, "streams": streams}
            monkeypatch.setattr(
                mod.subprocess, "check_output", lambda cmd: json.dumps(info).encode()
            )

        return fake

    @pytest.fixture
    def target(self, steps):
        from digestlib.prepare import cmd_init

        return cmd_init

    def test_makes_settings_without_recording(self, target, ep, steps, capsys):
        # act
        target(ep, None)

        # assert
        expected = (
            (True, True),
            [("sync_lib", False), "transcripts"],
            ["作成", "作成", "録画", "次"],
        )
        actual = (
            (ep.digesta_local.exists(), ep.digesta.exists()),
            steps,
            [line.split(":")[0] for line in capsys.readouterr().out.splitlines()],
        )
        assert expected == actual

    def test_extracts_audio_from_video(self, target, ep, recording, run, capsys):
        # arrange
        ep.digesta_local.write_text("mine", encoding="utf-8")
        ep.digesta.write_text("ours", encoding="utf-8")
        video = {"codec_type": "video", "width": 1920, "height": 1080, "r_frame_rate": "30/1"}
        recording("rec.mp4", [{"codec_type": "audio"}, video])
        calls = run()

        # act
        target(ep, None)

        # assert
        expected = (
            [
                "録画: rec.mp4 / 2:05.50 / 1920x1080 / 30/1 fps",
                "作成: digest/work/audio16k.wav",
            ],
            [(ep.root / "rec.mp4", ep.work / "audio16k.wav")],
            ("mine", "ours"),
        )
        actual = (
            capsys.readouterr().out.splitlines()[:2],
            [(cmd[5], cmd[-1]) for cmd in calls],
            (ep.digesta_local.read_text(), ep.digesta.read_text()),
        )
        assert expected == actual

    def test_keeps_audio_already_extracted(self, target, ep, recording, run, capsys):
        # arrange
        (ep.work / "audio16k.wav").write_bytes(b"RIFF")
        recording("rec.m4a", [{"codec_type": "audio"}])
        calls = run()

        # act
        target(ep, None)

        # assert
        line = capsys.readouterr().out.splitlines()[2]
        assert (line.split("(")[0], calls) == ("録画: rec.m4a / 2:05.50 / 音声のみ", [])


class TestImportTranscripts:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import import_transcripts

        return import_transcripts

    def test_imports_captions_documents_and_notes(self, target, ep, run, pandoc, capsys):
        # arrange
        pandoc("/usr/local/bin/pandoc")
        calls = run()
        (ep.root / "README.md").write_text("readme", encoding="utf-8")
        (ep.root / "a.docx").write_bytes(b"docx")
        (ep.root / "a.vtt").write_text("00:00:01.000 --> 00:00:02.000\nhello\n", encoding="utf-8")
        (ep.root / "b.docx").write_bytes(b"docx")
        (ep.root / "d.txt").write_text("memo", encoding="utf-8")

        # act
        target(ep)

        # assert
        lines = capsys.readouterr().out.splitlines()
        expected = (
            [["pandoc", ep.root / "b.docx", ep.work / "transcript_2.md"]],
            ("[00:00:01] hello\n", "memo"),
            "a.docx",
            [
                "文字起こし・メモ:",
                "  digest/work/transcript_1.md ← a.vtt",
                "  digest/work/transcript_2.md ← b.docx",
                "  digest/work/transcript_3.md ← d.txt",
            ],
        )
        actual = (
            [[cmd[0], cmd[1], cmd[-1]] for cmd in calls],
            (
                (ep.work / "transcript_1.md").read_text(encoding="utf-8"),
                (ep.work / "transcript_3.md").read_text(encoding="utf-8"),
            ),
            lines[0].rsplit(": ", 1)[1],
            lines[1:],
        )
        assert expected == actual

    def test_keeps_transcripts_already_imported(self, target, ep, run, pandoc):
        # arrange
        pandoc("/usr/local/bin/pandoc")
        calls = run()
        (ep.root / "b.docx").write_bytes(b"docx")
        (ep.root / "c.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nhello\n")
        (ep.root / "d.md").write_text("memo", encoding="utf-8")
        for n in (1, 2, 3):
            (ep.work / f"transcript_{n}.md").write_text("keep", encoding="utf-8")

        # act
        target(ep)

        # assert
        texts = [(ep.work / f"transcript_{n}.md").read_text() for n in (1, 2, 3)]
        assert (calls, texts) == ([], ["keep", "keep", "keep"])

    def test_tells_when_nothing_is_found(self, target, ep, pandoc, capsys):
        # arrange
        pandoc(None)
        (ep.root / "b.docx").write_bytes(b"docx")

        # act
        target(ep)

        # assert
        assert capsys.readouterr().out.startswith("文字起こしが見つからない")


class TestCaptionToMd:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import caption_to_md

        return caption_to_md

    def test_joins_lines_of_same_speaker(self, target):
        # arrange
        text = (
            "WEBVTT\r\n"
            "\r\n"
            "00:00:01.000 --> 00:00:02.000\n"
            "<v Alice>hello</v>\n"
            "\n"
            "2\n"
            "00:00:03,000 --> 00:00:04,000\n"
            "Alice: world\n"
            "\n"
            "00:05.000 --> 00:06.000\n"
            "Bob: hi\n"
            "\n"
            "00:00:07.000 --> 00:00:08.000\n"
            "\n"
            "00:01:00.000 --> 00:01:01.000\n"
            "<i>plain</i>\n"
        )

        # act
        actual = target(text)

        # assert
        expected = "[00:00:01] Alice: hello world\n\n[00:00:05] Bob: hi\n\n[00:01:00] plain\n"
        assert actual == expected


class TestCmdMinutes:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import cmd_minutes

        return cmd_minutes

    @pytest.fixture
    def minutes(self, ep):
        (ep.digest / "minutes.md").write_text("# 議事録\n", encoding="utf-8")
        return ep.digest / "minutes.md"

    def test_copies_markdown(self, target, ep, minutes, run):
        # arrange
        calls = run()

        # act
        target(ep, SimpleNamespace(format=None))

        # assert
        assert ((ep.out / "minutes.md").read_text(encoding="utf-8"), calls) == ("# 議事録\n", [])

    def test_converts_to_docx_with_pandoc(self, target, ep, minutes, run, pandoc, mod, capsys):
        # arrange
        pandoc("/usr/local/bin/pandoc")
        calls = run()

        # act
        target(ep, SimpleNamespace(format="both"))

        # assert
        expected = (
            [
                [
                    "pandoc",
                    minutes,
                    "-f",
                    "gfm",
                    "-o",
                    ep.out / "minutes.docx",
                    "--reference-doc",
                    mod.SKILL / "assets/reference.docx",
                ]
            ],
            f"出力: {ep.out / 'minutes.md'}\n出力: {ep.out / 'minutes.docx'}\n",
        )
        assert expected == (calls, capsys.readouterr().out)

    def test_dies_without_pandoc(self, target, ep, minutes, pandoc):
        # arrange
        pandoc(None)

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(format="docx"))

        # assert
        assert ("pandoc が必要" in str(e.value), ep.out.exists()) == (True, True)

    def test_dies_on_unknown_format(self, target, ep, minutes):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(format="pdf"))

        # assert
        assert str(e.value) == "エラー: 議事録の形式は md / docx / both のどれか"

    def test_dies_without_minutes(self, target, ep):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(format=None))

        # assert
        assert str(e.value) == "エラー: digest/minutes.md がない"


class TestCmdSheet:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import cmd_sheet

        return cmd_sheet

    def test_tiles_frames_at_every_step(self, target, ep, run, monkeypatch, mod, capsys):
        # arrange
        monkeypatch.setattr(mod, "dur_of", lambda video: 25.0)
        calls = run(lambda f: Image.new("RGB", (640, 360)).save(f))
        (ep.work / "sheet").mkdir()
        (ep.work / "sheet/99999.jpg").write_bytes(b"old")

        # act
        target(ep, SimpleNamespace(step=10))

        # assert
        expected = (
            [(5, "00005.jpg"), (15, "00015.jpg")],
            ("tile=4x1", ep.work / "sheet.jpg"),
            False,
            f"2 フレーム → {ep.work / 'sheet.jpg'}\n",
        )
        actual = (
            [(cmd[4], cmd[-1].name) for cmd in calls[:-1]],
            (calls[-1][8], calls[-1][-1]),
            (ep.work / "sheet").exists(),
            capsys.readouterr().out,
        )
        assert expected == actual


class TestCmdGrid:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import cmd_grid

        return cmd_grid

    def test_draws_grid_on_frame(self, target, ep, run):
        # arrange
        calls = run()

        # act
        target(ep, SimpleNamespace(args=["12.50"]))

        # assert
        expected = [
            ("12.50", ep.video, "drawgrid=w=100:h=100:t=1:c=red@0.6", ep.work / "grid_12.5.jpg")
        ]
        assert expected == [(cmd[4], cmd[6], cmd[10], cmd[-1]) for cmd in calls]


class TestCmdCrop:
    @pytest.fixture
    def target(self):
        from digestlib.prepare import cmd_crop

        return cmd_crop

    def test_finds_shared_screen(self, target, ep, run, capsys):
        # arrange
        def frame(path):
            """左に共有画面(白)、隙間をあけて右に参加者のタイル(灰色)がある、黒地の画面"""
            im = Image.new("RGB", (200, 100), "black")
            im.paste((255, 255, 255), (10, 10, 120, 80))
            im.paste((128, 128, 128), (150, 0, 190, 100))
            im.save(path)

        run(write=frame)

        # act
        target(ep, SimpleNamespace(args=["12.50"]))

        # assert
        raw = ep.work / "crop_12.5.png"
        expected = (
            f"12.5s: 共有画面 x=10〜120 y=10〜80 → crop: '110:70:10:10'  (確認用 {raw})",
            (255, 0, 0),
        )
        actual = (capsys.readouterr().out.splitlines()[0], Image.open(raw).getpixel((10, 40)))
        assert expected == actual
