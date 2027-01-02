import json
import os
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

CLIPS = [{"start": 0, "end": 10}, {"start": 20, "end": 30}]


@pytest.fixture
def ep(tmp_path):
    """会議の代わり。digest / work / lib のフォルダと、録画のファイルだけを持つ"""
    root = tmp_path.resolve()
    for name in ("digest", "work/frames", "work/seg", "lib"):
        (root / name).mkdir(parents=True)
    for name in ("fonts.css", "overlay.html", "transition.html"):
        (root / "lib" / name).write_text(name, encoding="utf-8")
    (root / "rec.mp4").write_bytes(b"video")
    return SimpleNamespace(
        digest=root / "digest",
        work=root / "work",
        lib=root / "lib",
        video=root / "rec.mp4",
        fps=30,
        paper="#fffdf7",
        clip_size=(1280, 720),
        wide=False,
        compact=False,
        karaoke=False,
        style_dir=root / "style",
        style={"subtitle_font": "Noto Sans JP Bold", "accent": "#ff0000"},
        cfg={"clean_audio": True, "topic_title": "top-left"},
        ass_head="[sub]\n",
        full_ass_head="[full]\n",
    )


@pytest.fixture
def ffmpeg(monkeypatch):
    """ffmpeg の代わり。呼ばれたコマンドを控え、出力のファイルを書く"""
    from digestlib import edit

    calls = []

    def fake(cmd, cwd=None):
        calls.append(SimpleNamespace(cmd=cmd, cwd=cwd))
        Path(cmd[-1]).write_bytes(b"mkv")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(edit, "run", fake)
    return calls


def inputs_of(cmd):
    """ffmpeg のコマンドのうち、入力の部分"""
    return [str(x) for x in cmd[4 : cmd.index("-filter_complex")]]


def filters_of(cmd):
    """ffmpeg のコマンドのうち、filter_complex の中身(; で分けたもの)"""
    return cmd[cmd.index("-filter_complex") + 1].split(";")


class TestCropFilter:
    @pytest.fixture
    def target(self):
        from digestlib.edit import crop_filter

        return crop_filter

    @pytest.mark.parametrize(
        ("crop", "expected"),
        [
            ("full", "scale=1280:720:force_original_aspect_ratio=decrease:flags=lanczos:"),
            ("1920:1080:0:0", "crop=1920:1080:0:0,scale=1280:720:flags=lanczos:"),
            ("800:800:0:0", "crop=800:800:0:0,scale=-2:720:flags=lanczos:"),
            ("1920:500:0:0", "crop=1920:500:0:0,scale=1280:-2:flags=lanczos:"),
        ],
    )
    def test_scales_by_aspect_ratio(self, target, crop, expected):
        # act
        actual = target(crop, 1280, 720)

        # assert
        assert actual.split("in_color_matrix")[0] == expected


class TestSwitch:
    @pytest.fixture
    def target(self):
        """344.6 秒から始まる clip の、コマごとに映る人。録画の最初のコマは、しばしば 0 秒より少しあとに来る"""
        from digestlib.edit import switch

        def call(turns, fps, frames):
            (head, *parts, tail), out = switch("0:v", "f0", turns, {"山田": "Y", "佐藤": "S"}, fps)
            assert (f"fps={fps}:start_time=0," in head, tail.endswith(f"[{out}]")) == (True, True)
            shown = []
            for part in parts:
                first, last, who = re.findall(
                    r"start_frame=(\d+)(?::end_frame=(\d+))?,.*,([YS]),", part
                )[0]
                shown += [who] * (int(last or frames) - int(first))
            return "".join(shown)

        return call

    @pytest.mark.parametrize("fps", [24, 30])
    @pytest.mark.parametrize("at", [0.5, 0.99, 1.01])
    def test_switches_on_nearest_frame(self, target, fps, at):
        # arrange
        turns = [(344.6, 344.6 + at, "山田"), (344.6 + at, 345.6 + at, "佐藤")]
        frames = round((1 + at) * fps)

        # act
        actual = target(turns, fps, frames)

        # assert
        assert actual == "Y" * round(at * fps) + "S" * (frames - round(at * fps))

    def test_returns_to_same_person(self, target):
        # act
        actual = target([(0, 1, "山田"), (1, 2, "佐藤"), (2, 3, "山田")], 4, 12)

        # assert
        assert actual == "YYYYSSSSYYYY"


class TestEnc:
    @pytest.fixture
    def target(self):
        from digestlib.edit import enc

        return enc

    def test_returns_encoder_options_with_fps(self, target, ep):
        # act
        actual = target(ep)

        # assert
        assert (actual[:6], actual[actual.index("-r") + 1]) == (
            ["-c:v", "libx264", "-preset", "fast", "-crf", "15"],
            "30",
        )


class TestTransition:
    @pytest.fixture
    def target(self):
        from digestlib.edit import transition

        return transition

    @pytest.mark.parametrize(
        ("spec", "side", "expected"),
        [
            ({"type": "cut", "d": 3}, "join", ("cut", 0.0)),
            ({"type": "circles"}, "join", ("circles", 1.0)),
            ({"type": "circles"}, "in", ("circles", 0.5)),
            ({"type": "fade"}, "join", ("fade", 0.3)),
            ({"type": "fade", "d": "2"}, "out", ("fade", 2.0)),
        ],
    )
    def test_returns_name_and_seconds(self, target, spec, side, expected):
        # act
        actual = target(spec, side)

        # assert
        assert actual == expected

    @pytest.mark.parametrize(
        ("spec", "expected"),
        [
            ("fade", "トランジションに type が必要"),
            ({"d": 1}, "トランジションに type が必要"),
            ({"type": "fade", "d": 0}, "トランジションの d は0秒より長く60秒以内"),
        ],
    )
    def test_rejects_bad_spec(self, target, spec, expected):
        # act
        with pytest.raises(ValueError) as e:
            target(spec)

        # assert
        assert str(e.value) == expected


class TestXfade:
    @pytest.fixture
    def target(self):
        from digestlib.edit import xfade

        return xfade

    def test_renames_only_own_names(self, target):
        # act
        actual = [target("flash"), target("dip"), target("wipeleft")]

        # assert
        assert actual == ["fadewhite", "fadeblack", "wipeleft"]


class TestClipFx:
    @pytest.fixture
    def target(self):
        from digestlib.edit import clip_fx

        return clip_fx

    def test_lets_clip_override_topic(self, target):
        # act
        actual = target({"fx": {"speed": 2, "smooth": True}}, {"fx": {"speed": 3}})

        # assert
        assert actual == {"speed": 3, "smooth": True}


class TestJoinOverlap:
    @pytest.fixture
    def target(self):
        from digestlib.edit import join_overlap

        return join_overlap

    @pytest.mark.parametrize(
        ("topic", "expected"),
        [
            ({}, 0),
            ({"join": {"type": "circles"}}, 0),
            ({"join": {"type": "fade", "d": 0.5}}, 0.5),
        ],
    )
    def test_overlaps_only_for_xfade(self, target, topic, expected):
        # act
        actual = target(topic)

        # assert
        assert actual == expected


class TestTimeline:
    @pytest.fixture
    def target(self):
        from digestlib.edit import timeline

        return timeline

    def test_places_clips_with_speed_and_overlap(self, target):
        # arrange
        topic = {
            "clips": [{"start": 0, "end": 4, "fx": {"speed": 2}}, {"start": 10, "end": 14}],
            "join": {"type": "fade", "d": 0.5},
        }

        # act
        actual = [row[1:] for row in target(topic)]

        # assert
        assert actual == [(0.0, 0.0, 2.0, 2.0), (10.0, 1.5, 4.0, 1.0)]

    def test_rejects_bad_speed(self, target):
        # act
        with pytest.raises(ValueError) as e:
            list(target({"clips": [{"start": 0, "end": 4, "fx": {"speed": 0}}]}))

        # assert
        assert str(e.value) == "speed は正の数"


class TestLutPath:
    @pytest.fixture
    def target(self):
        from digestlib.edit import lut_path

        return lut_path

    def test_returns_path_under_digest(self, target, ep):
        # act
        actual = target(ep, "lut:luts/a.cube")

        # assert
        assert actual == ep.digest / "luts/a.cube"


class TestCheckEffects:
    @pytest.fixture
    def target(self, monkeypatch):
        from digestlib import edit

        monkeypatch.setattr(edit, "transition_names", lambda: {"fade", "fadewhite"})
        return edit.check_effects

    @pytest.mark.parametrize(
        "topic",
        [
            {"in": {"type": "fade"}},
            {
                "clips": [{"start": 0, "end": 4, "fx": {"grade": "lut:a.cube"}}, *CLIPS],
                "fx": {"smooth": True, "kenburns": "in", "grade": "warm"},
                "in": {"type": "cut"},
                "join": {"type": "flash", "d": 0.5},
                "out": {"type": "circles", "colors": ["#fff", "red"]},
            },
        ],
    )
    def test_accepts_valid_topic(self, target, ep, topic):
        # arrange
        (ep.digest / "a.cube").write_text("lut", encoding="utf-8")

        # act
        actual = target(ep, topic)

        # assert
        assert actual is None

    @pytest.mark.parametrize(
        ("topic", "expected"),
        [
            ({"join": {"type": "fade"}}, "join / fx は clips の話題に指定する"),
            ({"clips": CLIPS, "fx": {"blur": 1}}, "知らない fx: {'blur': 1}"),
            (
                {"clips": [{"start": 0, "end": 4, "subs": [[0, 1, "a"]]}], "fx": {"speed": 2}},
                "speed を指定した clip には字幕を書けない",
            ),
            ({"clips": CLIPS, "fx": {"kenburns": "up"}}, "kenburns は in / out"),
            ({"clips": CLIPS, "fx": {"smooth": "yes"}}, "smooth は true / false"),
            ({"clips": CLIPS, "fx": {"grade": 1}}, "grade は文字列"),
            ({"clips": CLIPS, "fx": {"grade": "lut:none.cube"}}, "LUT がない: lut:none.cube"),
            ({"clips": CLIPS, "fx": {"grade": "sepia"}}, "知らない grade: sepia"),
            ({"in": {"type": "circles"}}, "図形のつなぎ(circles)は clips の話題に指定する"),
            (
                {"clips": CLIPS, "in": {"type": "circles", "colors": "red"}},
                "colors は色(#rrggbb など)のリスト",
            ),
            ({"clips": CLIPS, "out": {"type": "nope"}}, "知らないトランジション: nope"),
            ({"clips": CLIPS, "in": {"type": "fade", "d": 6}}, "in の d は clip の長さの半分まで"),
        ],
    )
    def test_rejects_bad_topic(self, target, ep, topic, expected):
        # act
        with pytest.raises(ValueError) as e:
            target(ep, topic)

        # assert
        assert str(e.value) == expected


class TestTransitionNames:
    @pytest.fixture
    def target(self):
        from digestlib.edit import transition_names

        transition_names.cache_clear()
        yield transition_names
        transition_names.cache_clear()

    def test_reads_names_from_ffmpeg_help(self, target, monkeypatch):
        # arrange
        from digestlib import edit

        text = (
            "xfade AVOptions:\n"
            "   transition        <int>        ..FV....... set cross fade transition\n"
            "     custom          -1           ..FV.......\n"
            "     fade            0            ..FV.......\n"
            "     wipeleft        1            ..FV.......\n"
        )
        monkeypatch.setattr(edit, "run", lambda cmd: subprocess.CompletedProcess(cmd, 0, text, ""))

        # act
        actual = target()

        # assert
        assert actual == {"fade", "wipeleft"}


class TestVideoFx:
    @pytest.fixture
    def target(self):
        from digestlib.edit import video_fx

        return video_fx

    def test_returns_nothing_without_effects(self, target, ep):
        # act
        actual = target(ep, {}, 4.0)

        # assert
        assert actual == []

    def test_builds_filters_in_fixed_order(self, target, ep):
        # arrange
        fx = {"kenburns": "in", "grade": "warm", "vignette": True, "letterbox": True}

        # act
        actual = target(ep, fx, 4.0)

        # assert
        assert actual == [
            "scale=w='2*ceil(640*(1+0.12*(t/4.0)))':h='2*ceil(360*(1+0.12*(t/4.0)))':eval=frame",
            "crop=1280:720",
            "setsar=1",
            "colortemperature=temperature=5200",
            "vignette=PI/5",
            "drawbox=0:0:iw:92:black:t=fill",
            "drawbox=0:ih-92:iw:92:black:t=fill",
        ]

    def test_copies_lut_into_work(self, target, ep):
        # arrange
        from digestlib.common import sha

        (ep.digest / "a.cube").write_bytes(b"lut")
        name = f"lut_{sha(b'lut')}.cube"

        # act
        actual = target(ep, {"kenburns": "out", "grade": "lut:a.cube"}, 4.0)

        # assert
        assert (actual[0].count("1-t/4.0"), actual[3:], (ep.work / name).read_bytes()) == (
            2,
            [f"lut3d={name}"],
            b"lut",
        )

    def test_keeps_lut_already_copied(self, target, ep):
        # arrange
        from digestlib.common import sha

        (ep.digest / "a.cube").write_bytes(b"lut")
        local = ep.work / f"lut_{sha(b'lut')}.cube"
        local.write_bytes(b"copied before")

        # act
        target(ep, {"grade": "lut:a.cube"}, 4.0)

        # assert
        assert local.read_bytes() == b"copied before"


class TestEdges:
    @pytest.fixture
    def target(self):
        from digestlib.edit import edges

        return edges

    def test_returns_layer_as_is_without_specs(self, target, ep):
        # act
        actual = target(ep, "[0:v]null", {}, 4.0, (1280, 720))

        # assert
        assert actual == "[0:v]null"

    def test_fades_in_from_paper(self, target, ep):
        # arrange
        norm = "format=gbrp,setsar=1,setpts=PTS-STARTPTS,fps=30,settb=1/30"

        # act
        actual = target(ep, "[0:v]null", {"in": {"type": "fade", "d": 0.5}}, 4.0, (1280, 720))

        # assert
        assert actual == (
            f"[0:v]null,{norm}[content];color=c=#fffdf7:s=1280x720:r=30:d=0.5,{norm}[paper];"
            "[paper][content]xfade=transition=fade:duration=0.5:offset=0"
            ",tpad=stop_mode=clone:stop_duration=4.0,trim=duration=4.0"
        )

    def test_skips_cut_and_flashes_out_to_white(self, target, ep):
        # arrange
        specs = {"in": {"type": "cut"}, "out": {"type": "flash", "d": 0.5}}

        # act
        actual = target(ep, "[0:v]null", specs, 4.0, (1280, 720))

        # assert
        assert actual.split(";")[1:] == [
            (
                "color=c=white:s=1280x720:r=30:d=0.5,"
                "format=gbrp,setsar=1,setpts=PTS-STARTPTS,fps=30,settb=1/30[paper]"
            ),
            (
                "[content][paper]xfade=transition=fadewhite:duration=0.5:offset=3.5"
                ",tpad=stop_mode=clone:stop_duration=4.0,trim=duration=4.0"
            ),
        ]

    def test_dies_when_longer_than_half(self, target, ep):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep, "[0:v]null", {"out": {"type": "fade", "d": 3}}, 4.0, (1280, 720))

        # assert
        assert str(e.value) == "エラー: out の d は区切りの長さの半分まで"


class TestTopicTime:
    @pytest.fixture
    def target(self):
        from digestlib.edit import topic_time

        return topic_time

    def test_converts_recording_time_to_topic_time(self, target):
        # act
        actual = target(10.0, 1.5, 2.0, "14")

        # assert
        assert actual == 3.5


class TestSwitches:
    @pytest.fixture
    def target(self):
        from digestlib.edit import switches

        return switches

    def test_places_people_on_topic_time(self, target, ep):
        # arrange
        clips = [
            {"start": 0, "end": 10},
            {"start": 20, "end": 30, "follow": [[20, "山田"], [24, "佐藤"]], "fx": {"speed": 2}},
        ]

        # act
        actual = target(ep, {"clips": clips})

        # assert
        assert actual == [[], [(10, 20, "山田"), (12, 24, "佐藤")]]

    def test_returns_nothing_for_slide(self, target, ep):
        # act
        actual = target(ep, {"slide": {}})

        # assert
        assert actual == []


class TestOverlays:
    @pytest.fixture
    def target(self):
        from digestlib.edit import overlays

        return overlays

    def test_returns_nothing_without_fields(self, target, ep):
        # act
        actual = list(target(ep, {"clips": CLIPS}, []))

        # assert
        assert actual == []

    def test_places_each_kind_on_topic_time(self, target, ep):
        # arrange
        (ep.digest / "ov.html").write_text("<p>", encoding="utf-8")
        topic = {
            "clips": CLIPS,
            "telop": [
                {"text": "要点", "at": 1},
                {"style": "list", "items": ["a\nb", "c"], "at": 22, "end": 25},
            ],
            "lower_third": [{"name": "山田", "at": 2, "d": 3}],
            "overlays": [{"html": "ov.html", "at": 3}],
        }
        warns = []

        # act
        actual = list(target(ep, topic, warns))

        # assert
        assert (actual, warns) == (
            [
                (1.0, 2.5, {"text": "要点", "at": 1, "kind": "telop", "d": 2.5, "style": "impact"}),
                (
                    12.0,
                    3.0,
                    {
                        "style": "list",
                        "items": "a b\nc",
                        "at": 22,
                        "end": 25,
                        "kind": "telop",
                        "d": 3.0,
                    },
                ),
                (2.0, 3.0, {"name": "山田", "at": 2, "kind": "lower", "d": 3.0}),
                (3.0, 3.0, {"html": "ov.html", "at": 3, "kind": "html", "d": 3.0}),
            ],
            [],
        )

    @pytest.fixture
    def words(self, ep):
        """asr.py windows --asr が書く、語の時刻"""
        (ep.work / "win").mkdir()
        items = [[21, 22, "150"], [22, 23, "万人"], [25, 26, "拍手"], [28, 29, "拍手"]]
        text = json.dumps([{"words": items}])
        (ep.work / "win/20.json").write_text(text, encoding="utf-8")

    def test_places_item_when_word_is_spoken(self, target, ep, words):
        # arrange
        topic = {"clips": CLIPS, "telop": [{"text": "増加", "at": "150万人", "end": 24}]}

        # act
        actual = list(target(ep, topic, []))

        # assert
        item = {"text": "増加", "at": 21, "end": 24, "kind": "telop", "d": 3.0, "style": "impact"}
        assert actual == [(11.0, 3.0, item)]

    @pytest.mark.parametrize(
        ("at", "expected"),
        [
            ("乾杯", "telop の at「乾杯」が、clips の語の時刻に見つからない"),
            ("拍手", "telop の at「拍手」を 2 回言っている(25秒、28秒)"),
        ],
    )
    def test_rejects_word_without_single_time(self, target, ep, words, at, expected):
        # act
        with pytest.raises(ValueError) as e:
            list(target(ep, {"clips": CLIPS, "telop": [{"text": "a", "at": at}]}, []))

        # assert
        assert str(e.value).split("。")[0] == expected

    def test_warns_long_and_overlapping_telop(self, target, ep):
        # arrange
        long = "あ" * 17
        topic = {"clips": CLIPS, "telop": [{"text": long, "at": 1}, {"text": "次", "at": 2}]}
        warns = []

        # act
        list(target(ep, topic, warns))

        # assert
        assert warns == [f"telop が長い: {long}", "telop が重なる: 2.0秒"]

    @pytest.mark.parametrize(
        ("fields", "expected"),
        [
            ({"clips": [], "telop": [{"text": "a"}]}, "telop は clips の話題にリストで指定する"),
            ({"telop": ["a"]}, "telop に text が必要"),
            (
                {"telop": [{"style": "list", "items": []}]},
                "telop の list には items(箇条のリスト)が必要",
            ),
            ({"lower_third": [{}]}, "lower_third に name が必要"),
            ({"telop": [{"text": "a", "at": 50}]}, "telop の at=50.0 が clips の範囲外"),
            ({"telop": [{"text": "a", "at": 1, "d": 0}]}, "telop の表示時間が不正"),
            ({"telop": [{"text": "a", "at": 1, "style": "zzz"}]}, "telop の style が不正: zzz"),
            (
                {"lower_third": [{"name": "a", "at": 1, "style": "zzz"}]},
                "lower_third の style が不正: zzz",
            ),
            (
                {"overlays": [{"html": "none.html", "at": 1}]},
                "overlays の HTML が digest 以下にない: none.html",
            ),
        ],
    )
    def test_rejects_bad_item(self, target, ep, fields, expected):
        # act
        with pytest.raises(ValueError) as e:
            list(target(ep, {"clips": CLIPS, **fields}, []))

        # assert
        assert str(e.value).split("(使える")[0] == expected


class TestChapterBand:
    @pytest.fixture
    def target(self):
        from digestlib.edit import chapter_band

        return chapter_band

    @pytest.fixture
    def episode(self):
        return {"chapters": [{"title": "表彰", "color": "teal"}]}

    @pytest.mark.parametrize(
        ("compact", "wide", "topic"), [(False, True, 0), (True, False, 0), (True, True, 1)]
    )
    def test_skips_band(self, target, ep, episode, compact, wide, topic):
        # arrange
        ep.compact, ep.wide = compact, wide

        # act
        actual = target(ep, episode, 1, topic)

        # assert
        assert actual == []

    def test_uses_chapter_color_of_style(self, target, ep, episode):
        # arrange
        ep.compact = ep.wide = True
        ep.style_dir.mkdir()
        (ep.style_dir / "pict.js").write_text(
            'const PAL = { teal: { hex: "#11a08f", tint: "#dcf4f0" } };', encoding="utf-8"
        )
        (ep.style_dir / "rough.js").write_text("", encoding="utf-8")

        # act
        actual = target(ep, episode, 1, 0)

        # assert
        item = {
            "kind": "chapter",
            "style": "chapter",
            "d": 4.0,
            "text": "表彰",
            "sub": 1,
            "color": "#11a08f",
        }
        assert actual == [(0.3, 4.0, item)]


class TestOverlayFonts:
    @pytest.fixture
    def fonts(self, monkeypatch, tmp_path):
        """フォントの取得の代わり。頼まれたフォントの名前を控える"""
        from digestlib import edit

        asked = []
        monkeypatch.setattr(edit, "FONT_CACHE", tmp_path / "fonts")
        monkeypatch.setattr(edit, "ensure_fonts", lambda fonts: asked.append(list(fonts)))
        return asked

    @pytest.fixture
    def target(self):
        from digestlib.edit import overlay_fonts

        return overlay_fonts

    def test_writes_css_with_font_of_style(self, target, ep, fonts, tmp_path):
        # act
        actual = target(ep, "pop")

        # assert
        uri = (tmp_path / "fonts/MochiyPopOne-Regular.ttf").as_uri()
        assert (
            fonts,
            (ep.lib / "overlay-fonts.css").read_text(encoding="utf-8") == actual,
            f'@font-face{{font-family:"Mochiy Pop One";font-weight:400;src:url("{uri}")}}'
            in actual.splitlines(),
        ) == ([["NotoSansJP-Black.ttf", "MochiyPopOne-Regular.ttf"]], True, True)

    def test_leaves_same_css_untouched(self, target, ep, fonts):
        # arrange
        path = ep.lib / "overlay-fonts.css"
        target(ep, None)
        os.utime(path, (1000, 1000))

        # act
        target(ep, None)

        # assert
        assert (fonts, path.stat().st_mtime) == ([["NotoSansJP-Black.ttf"]] * 2, 1000)


class TestGraphicLayers:
    @pytest.fixture
    def target(self):
        from digestlib.edit import graphic_layers

        return graphic_layers

    def test_returns_nothing_without_clips(self, target):
        # act
        actual = list(target({"in": {"type": "circles"}}))

        # assert
        assert actual == []

    def test_puts_graphics_on_edges_and_seams(self, target):
        # arrange
        topic = {
            "clips": [*CLIPS, {"start": 40, "end": 44}],
            "in": {"type": "circles", "colors": ["#fff", "red"]},
            "join": {"type": "stars", "d": 2},
            "out": {"type": "drip"},
        }
        join = {"kind": "transition", "look": "stars", "d": 2.0, "phase": "both"}

        # act
        actual = list(target(topic))

        # assert
        assert actual == [
            (
                0.0,
                0.5,
                {
                    "kind": "transition",
                    "look": "circles",
                    "d": 0.5,
                    "phase": "in",
                    "colors": "#fff,red",
                },
            ),
            (9.0, 2.0, join),
            (19.0, 2.0, join),
            (23.5, 0.5, {"kind": "transition", "look": "drip", "d": 0.5, "phase": "out"}),
        ]

    def test_skips_plain_transitions(self, target):
        # act
        actual = list(target({"clips": CLIPS, "in": {"type": "fade"}}))

        # assert
        assert actual == []


class TestRenderOverlay:
    @pytest.fixture
    def captures(self, monkeypatch):
        """ブラウザでの撮影の代わり。開いた URL と引数を控え、コマを 1 枚書く"""
        from digestlib import edit

        calls = []

        def capture_html(ep, browser, url, fd, d, clock=False, alpha=False, still=False):
            calls.append(SimpleNamespace(url=url, d=d, clock=clock, alpha=alpha))
            (fd / "00000.png").write_bytes(b"png")

        monkeypatch.setattr(edit, "capture_html", capture_html)
        monkeypatch.setattr(edit, "overlay_fonts", lambda ep, style: f"fonts of {style}")
        return calls

    @pytest.fixture
    def target(self):
        from digestlib.edit import render_overlay

        return render_overlay

    def test_captures_builtin_telop(self, target, ep, captures):
        # arrange
        item = {"kind": "telop", "style": "pop", "text": "要点", "d": 2.5}

        # act
        fd = target(ep, "browser", item, False)

        # assert
        call = captures[0]
        assert (
            sorted(f.name for f in fd.iterdir()),
            call.url,
            (call.d, call.clock, call.alpha),
        ) == (
            ["00000.png", "done", "done.key"],
            (ep.lib / "overlay.html").as_uri()
            + "#kind=telop&style=pop&text=%E8%A6%81%E7%82%B9&d=2.5"
            + "&font=Noto+Sans+JP&accent=%23ff0000",
            (2.5, False, True),
        )

    def test_recaptures_custom_html_when_forced(self, target, ep, captures):
        # arrange
        ep.wide = True
        (ep.digest / "ov.html").write_text("<p>", encoding="utf-8")
        item = {"kind": "html", "html": "ov.html", "d": 3.0, "clock": True}
        stale = target(ep, "browser", item, False) / "stale.png"
        stale.write_bytes(b"png")

        # act
        target(ep, "browser", item, True)

        # assert
        assert (stale.exists(), [(c.url.split("&")[-1], c.clock) for c in captures]) == (
            False,
            [("layout=wide", True)] * 2,
        )

    def test_reuses_frames_of_same_transition(self, target, ep, captures):
        # arrange
        item = {"kind": "transition", "look": "circles", "d": 0.5, "phase": "in"}
        first = target(ep, "browser", item, False)

        # act
        actual = target(ep, "browser", item, False)

        # assert
        assert (actual, [c.url.split("#")[0] for c in captures]) == (
            first,
            [(ep.lib / "transition.html").as_uri()],
        )


class TestKaraokeColors:
    @pytest.fixture
    def target(self):
        from digestlib.edit import karaoke_colors

        return karaoke_colors

    @pytest.mark.parametrize(
        ("wide", "expected"),
        [
            pytest.param(True, ((255, 225, 60), (255, 255, 255)), id="録画の上は黄と白"),
            pytest.param(False, ((255, 0, 0), (118, 118, 118)), id="枠付きは accent と灰色"),
        ],
    )
    def test_returns_colors_for_layout(self, target, ep, wide, expected):
        # arrange
        ep.wide = wide

        # act
        actual = target(ep)

        # assert
        assert actual == expected


class TestKaraokeText:
    @pytest.fixture
    def target(self):
        from digestlib.edit import karaoke_text

        return karaoke_text

    @pytest.mark.parametrize(
        ("chunks", "expected"),
        [
            pytest.param(
                [("表彰", 1.2, 2), ("します", 2.5, 3.9)],
                "{\\k20}{\\kf80}表彰{\\k50}{\\kf140}します",
                id="語の間の無音では色を進めない",
            ),
            pytest.param(
                [("あ", 1, 1 + 1 / 3), ("い", 1 + 1 / 3, 1 + 2 / 3), ("う", 1 + 2 / 3, 2)],
                "{\\kf33}あ{\\kf34}い{\\kf33}う",
                id="丸めたずれをためない",
            ),
            pytest.param(
                [("あ", 0, 0.5), ("い", 0.5, 1.5)],
                "{\\kf0}あ{\\kf50}い",
                id="字幕が出る前に話した分は、初めから色を変えておく",
            ),
            pytest.param(
                [("あ", 1, 2), ("い", 2, 4), ("う", 4, 5)],
                "{\\kf100}あ{\\kf150}い{\\kf50}う",
                id="字幕が先に消えるときは、越える長さの分だけ手前から詰める",
            ),
        ],
    )
    def test_writes_time_of_each_chunk(self, target, chunks, expected):
        # act
        actual = target(chunks, 1, 4, ((0x99, 0x46, 0x22), (255, 255, 255)))

        # assert
        assert actual == "{\\1c&H224699&\\2c&HFFFFFF&}" + expected


class TestBuildTopic:
    @pytest.fixture
    def frame(self, ep):
        """枠の画像。隣に、枠を作った入力のハッシュ(.key)を置く"""
        path = ep.work / "frame_1_0.png"
        path.write_bytes(b"png")
        Path(str(path) + ".key").write_text("framekey", encoding="utf-8")
        return path

    @pytest.fixture
    def target(self, monkeypatch, tmp_path):
        from digestlib import edit

        def render(ep, browser, item, force):
            """画面の下から 4 割の高さに、横長の板を描く"""
            fd = ep.work / "frames" / item["kind"]
            fd.mkdir(exist_ok=True)
            im = Image.new("RGBA", (100, 100))
            im.paste((0, 0, 0, 255), (20, 50, 80, 60))
            im.save(fd / "00001.png")
            return fd

        monkeypatch.setattr(edit, "FONT_CACHE", tmp_path / "fonts")
        monkeypatch.setattr(edit, "render_overlay", render)
        monkeypatch.setattr(edit, "frame_size", lambda v: (1000, 1000))
        monkeypatch.setattr(edit, "find_faces", lambda *a: {"cuts": [], "faces": []})
        return edit.build_topic

    def test_dies_without_clips(self, target, ep, frame):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep, {"chapters": [{}]}, 1, 0, {"title": "予算"}, frame, ep.work / "seg", False)

        # assert
        assert str(e.value) == "エラー: cuts.yaml: 1章「予算」に clips がない"

    def test_builds_framed_clip_with_subs(self, target, ep, frame, ffmpeg, tmp_path):
        # arrange
        subs = [[10, 12, "こんにちは\nみなさん"], [20, 21, "範囲の外"]]
        topic = {"title": "予算", "clips": [{"start": 10, "end": 14, "subs": subs}]}
        e = {"chapters": [{"crop": "1920:1080:0:0"}]}
        seg = ep.work / "seg"

        # act
        actual = target(ep, e, 1, 0, topic, frame, seg, False)

        # assert
        from digestlib.common import CLEAN, RGB_IN, TOYUV

        cmd = ffmpeg[0].cmd
        assert {
            "returned": actual,
            "cwd": ffmpeg[0].cwd,
            "ass": (seg / "t10.ass").read_text(encoding="utf-8"),
            "inputs": inputs_of(cmd),
            "filters": filters_of(cmd),
            "out": (cmd[cmd.index("[a]") + 2], cmd[-1], (seg / "t10.mkv.key").exists()),
        } == {
            "returned": (4.0, True),
            "cwd": ep.work,
            "ass": "[sub]\nDialogue: 0,0:00:00.00,0:00:02.00,Sub,,0,0,0,,"
            "{\\pos(960,972)}こんにちは\\Nみなさん\n",
            "inputs": ["-ss", "10.000", "-t", "4.000", "-i", str(ep.video), "-i", str(frame)],
            "filters": [
                (
                    f"[0:v]crop=1920:1080:0:0,scale=1280:720:flags=lanczos:{RGB_IN},fps=30,setsar=1,"
                    "fade=t=in:st=0:d=0.25:color=white,fade=t=out:st=3.750:d=0.25:color=white[v0]"
                ),
                (
                    f"[0:a]aresample=48000,{CLEAN},"
                    "afade=t=in:st=0:d=0.06,afade=t=out:st=3.900:d=0.1[a0]"
                ),
                "[v0][a0]concat=n=1:v=1:a=1[cv][ca]",
                "[cv]pad=1920:1080:44:104:color=#fffdf7[pv]",
                (
                    "[pv][1:v]overlay=0:0:format=gbrp,format=rgb24,"
                    f"subtitles=seg/t10.ass:fontsdir={tmp_path / 'fonts'},format=rgb24,"
                    "fade=t=in:st=0:d=0.3:color=#fffdf7,fade=t=out:st=3.700:d=0.3:color=#fffdf7,"
                    f"{TOYUV}[v]"
                ),
                "[ca]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,asetpts=N/SR/TB[a]",
            ],
            "out": ("4.000", seg / "t10.mkv", True),
        }

    def test_reuses_segment_built_from_same_input(self, target, ep, frame, ffmpeg, monkeypatch):
        # arrange
        from digestlib import edit

        monkeypatch.setattr(edit, "dur_of", lambda p: 4.02)
        topic = {"title": "予算", "clips": [{"start": 10, "end": 14}]}
        args = (ep, {"chapters": [{}]}, 1, 0, topic, frame, ep.work / "seg")
        target(*args, False)

        # act
        actual = target(*args, False)

        # assert
        assert (actual, len(ffmpeg)) == ((4.02, False), 1)

    def test_builds_wide_clips_with_join_and_layers(self, target, ep, ffmpeg, tmp_path):
        # arrange
        ep.wide = True
        ep.clip_size = (1920, 1080)
        ep.cfg = {"clean_audio": False, "topic_title": "top-left"}
        (ep.digest / "a.cube").write_bytes(b"lut")
        topic = {
            "title": "予{算}",
            "clips": [
                {"start": 0, "end": 4, "fx": {"speed": 2, "smooth": True}},
                {"start": 10, "end": 14, "crop": "800:800:0:0", "subs": [[10, 14, "まとめ"]]},
            ],
            "fx": {"grade": "lut:a.cube"},
            "join": {"type": "flash", "d": 0.5},
            "in": {"type": "circles"},
            "out": {"type": "dip", "d": 0.4},
            "telop": [{"text": "要点", "at": 1}],
        }
        seg = ep.work / "seg"

        # act
        actual = target(ep, {"chapters": [{}, {}]}, 2, 1, topic, None, seg, False)

        # assert
        from digestlib.common import TOYUV

        fc = filters_of(ffmpeg[0].cmd)
        frames = ep.work / "frames"
        assert {
            "returned": actual,
            "ass": (seg / "t21.ass").read_text(encoding="utf-8").splitlines(),
            "inputs": inputs_of(ffmpeg[0].cmd),
            "first clip": fc[0].split(",")[3:7] + [fc[1]],
            "join": fc[4:8],
            "layers": [x.split("]")[0] + "]" + x.split(",")[-1] for x in fc[8:12:2]] + fc[9:12:2],
            "last": fc[-2].split("[content][paper]")[1],
        } == {
            "returned": (5.5, True),
            "ass": [
                "[full]",
                "Dialogue: 0,0:00:01.50,0:00:05.47,Full,,0,0,0,,{\\pos(960,972)}まとめ",
                (
                    "Dialogue: 1,0:00:00.00,0:00:03.00,Full,Topic,0,0,0,,"
                    "{\\an7\\pos(60,48)\\fs40\\fad(150,350)}2  /  予 算 "
                ),
            ],
            "inputs": ["-ss", "0.000", "-t", "4.000", "-i", str(ep.video)]
            + ["-ss", "10.000", "-t", "4.000", "-i", str(ep.video)]
            + ["-framerate", "30", "-i", str(frames / "telop/%05d.png")]
            + ["-framerate", "30", "-i", str(frames / "transition/%05d.png")],
            "first clip": [
                "setpts=(PTS-STARTPTS)/2.0",
                "minterpolate=fps=30:mi_mode=mci",
                "fps=30",
                "setsar=1",
                "anullsrc=r=48000:cl=stereo:d=2.0,apad,atrim=duration=2.0,asetpts=N/SR/TB[a0]",
            ],
            "join": [
                "[v0][v1]xfade=transition=fadewhite:duration=0.5:offset=1.5[x1]",
                "[a0][a1]acrossfade=d=0.5[y1]",
                "[x1]null[cv]",
                "[y1]anull[ca]",
            ],
            "layers": [
                "[2:v]setpts=PTS-STARTPTS+ceil(0.5/TB)[ov0]",
                "[3:v]setpts=PTS-STARTPTS+ceil(0.0/TB)[ov1]",
                "[cv][ov0]overlay=0:0:eof_action=pass:format=gbrp[cv0]",
                "[cv0][ov1]overlay=0:0:eof_action=pass:format=gbrp[cv1]",
            ],
            "last": "xfade=transition=fadeblack:duration=0.4:offset=5.1"
            ",tpad=stop_mode=clone:stop_duration=5.5,trim=duration=5.5,format=rgb24,"
            f"subtitles=seg/t21.ass:fontsdir={tmp_path / 'fonts'},format=rgb24,{TOYUV}[v]",
        }

    @pytest.fixture
    def faces(self, monkeypatch):
        """faces.py の代わり。1000x1000 の録画に映る顔を、渡された区間の頭に置く"""
        from digestlib import edit

        spans, boxes = [], []

        def find(ep, start, end, force):
            spans.append((start, end))
            return {"cuts": [], "faces": [[start, list(boxes)]]}

        monkeypatch.setattr(edit, "find_faces", find)
        return SimpleNamespace(spans=spans, boxes=boxes)

    @pytest.fixture
    def overlaid(self, target, ep, ffmpeg):
        """重ね表示を載せた話題を作り、置いた位置(ピクセル)を返す"""
        ep.cfg["speakers"] = {"山田": "500:500:0:0"}

        def build(**topic):
            args = (ep, {"chapters": [{"crop": "1000:1000:0:0"}]}, 1, 0)
            ep.wide, ep.clip_size = True, (1000, 1000)
            topic = {"title": "対談", "clips": [{"start": 10, "end": 20}], **topic}
            target(*args, topic, None, ep.work / "seg", False)
            return re.findall(r"overlay=(-?\d+:-?\d+):eof", " ".join(filters_of(ffmpeg[-1].cmd)))

        return build

    @pytest.mark.parametrize(
        ("box", "topic", "expected"),
        [
            pytest.param([400, 300, 100, 250], {}, "0:70", id="顔の下へずらす"),
            pytest.param([400, 100, 100, 100], {}, "0:0", id="重ならなければ動かさない"),
            pytest.param(
                [200, 150, 50, 125],
                {"clips": [{"start": 10, "end": 20, "follow": [[10, "山田"]]}]},
                "0:70",
                id="寄せた画面での顔の位置に合わせる",
            ),
            pytest.param(
                [400, 300, 100, 250],
                {"telop": [{"text": "要点", "at": 12, "avoid": False}]},
                "0:0",
                id="avoid: false は動かさない",
            ),
        ],
    )
    def test_keeps_telop_off_face(self, overlaid, faces, box, topic, expected):
        # arrange
        faces.boxes.append(box)

        # act
        actual = overlaid(**{"telop": [{"text": "要点", "at": 12}], **topic})

        # assert
        assert actual == [expected]

    def test_looks_at_faces_while_telop_is_shown(self, overlaid, faces):
        # arrange
        clips = [
            {"start": 10, "end": 14, "fx": {"speed": 2}},
            {"start": 30, "end": 40},
            {"start": 50, "end": 60},
        ]

        # act
        overlaid(clips=clips, telop=[{"text": "要点", "at": 12, "d": 3}])

        # assert
        assert faces.spans == [(12, 14), (30, 32)]

    def test_notes_face_still_hidden(self, overlaid, faces, capsys):
        # arrange
        faces.boxes.append([0, 0, 1000, 1000])

        # act
        overlaid(telop=[{"text": "要点", "at": 12}], lower_third=[{"name": "山田", "at": 12}])

        # assert
        notes = [x.split("。")[0] for x in capsys.readouterr().out.splitlines()]
        assert notes == ["注意: 「要点」が顔に重なる", "注意: 「山田」が顔に重なる"]

    def test_omits_topic_title_when_none(self, target, ep, ffmpeg):
        # arrange
        ep.wide = True
        ep.cfg = {"clean_audio": False, "topic_title": "none"}
        topic = {"title": "予算", "clips": [{"start": 10, "end": 14}], "join": {"type": "stars"}}
        seg = ep.work / "seg"

        # act
        target(ep, {"chapters": [{}]}, 1, 0, topic, None, seg, False)

        # assert
        fc = filters_of(ffmpeg[0].cmd)
        assert ((seg / "t10.ass").read_text(encoding="utf-8"), fc[0].split(",")[-2:], fc[1]) == (
            "[full]\n",
            ["fps=30", "setsar=1[v0]"],
            "[0:a]aresample=48000,highpass=f=70[a0]",
        )

    @pytest.fixture
    def words(self, ep):
        """asr.py windows --asr が書く、語の時刻"""

        def write(items):
            (ep.work / "win").mkdir(exist_ok=True)
            (ep.work / "win/10.json").write_text(json.dumps([{"words": items}]), encoding="utf-8")

        write([[10.5, 11, "表彰"], [11.5, 12, "します"], [14, 15, "拍手"]])
        return write

    def test_colors_subtitles_as_spoken(self, target, ep, frame, ffmpeg, words):
        # arrange
        first = [[10, 12, "表彰\nします"], [12.5, 13.5, "(会場が沸く)"]]
        clips = [
            {"start": 10, "end": 14, "subs": first},
            {"start": 13.5, "end": 15, "subs": [[13.5, 15, "拍手"]]},
        ]
        topic = {"title": "授与", "clips": clips, "join": {"type": "fade", "d": 0.5}}
        args = (ep, {"chapters": [{}]}, 1, 0, topic, frame, ep.work / "seg", False)
        ass = ep.work / "seg/t10.ass"
        target(*args)
        from digestlib.common import caption_cues

        cues = caption_cues(ass, 0)
        ep.karaoke = True
        ep.style["accent"] = "#994622"

        # act
        _, built = target(*args)

        # assert
        color = "{\\pos(960,972)}{\\1c&H224699&\\2c&H767676&}"
        assert (built, ass.read_text(encoding="utf-8").splitlines(), caption_cues(ass, 0)) == (
            True,
            [
                "[sub]",
                "Dialogue: 0,0:00:00.00,0:00:02.00,Sub,,0,0,0,,"
                + color
                + "{\\k50}{\\kf50}表彰\\N{\\k50}{\\kf50}します",
                "Dialogue: 0,0:00:02.50,0:00:03.50,Sub,,0,0,0,,{\\pos(960,972)}(会場が沸く)",
                "Dialogue: 0,0:00:03.50,0:00:04.97,Sub,,0,0,0,," + color + "{\\k50}{\\kf97}拍手",
            ],
            cues,
        )

    def test_keeps_segment_and_key_without_karaoke(self, target, ep, frame, ffmpeg, words):
        # arrange
        from digestlib.common import CLEAN, sha

        clips = [{"start": 10, "end": 14, "subs": [[10, 12, "表彰します"]]}]
        topic = {"title": "授与", "clips": clips}
        seg = ep.work / "seg"

        # act
        target(ep, {"chapters": [{}]}, 1, 0, topic, frame, seg, False)

        # assert
        # karaoke を足す前の鍵の材料
        key = sha("topic", clips, None, CLEAN, "[sub]\n", "#fffdf7", 30, "framekey", len(b"video"))
        assert (
            (seg / "t10.mkv.key").read_text(encoding="utf-8"),
            (seg / "t10.ass").read_text(encoding="utf-8"),
        ) == (
            key,
            "[sub]\nDialogue: 0,0:00:00.00,0:00:02.00,Sub,,0,0,0,,{\\pos(960,972)}表彰します\n",
        )

    @pytest.mark.parametrize(
        ("accent", "begin", "expected"),
        [("#ff0000", 10.5, False), ("#ff0000", 10.6, True), ("#00ff00", 10.5, True)],
    )
    def test_rebuilds_when_word_times_or_colors_change(
        self, target, ep, frame, ffmpeg, words, monkeypatch, accent, begin, expected
    ):
        # arrange
        from digestlib import edit

        monkeypatch.setattr(edit, "dur_of", lambda p: 4.0)
        ep.karaoke = True
        clips = [{"start": 10, "end": 14, "subs": [[10, 12, "表彰します"]]}]
        topic = {"title": "授与", "clips": clips}
        args = (ep, {"chapters": [{}]}, 1, 0, topic, frame, ep.work / "seg", False)
        target(*args)
        words([[begin, 11, "表彰"], [11.5, 12, "します"], [14, 15, "拍手"]])
        ep.style["accent"] = accent

        # act
        _, built = target(*args)

        # assert
        assert built == expected

    def test_switches_picture_but_not_sound(self, target, ep, frame, ffmpeg):
        # arrange
        from digestlib.edit import crop_filter

        ep.cfg["speakers"] = {"山田": "640:360:0:180"}
        clip = {"start": 10, "end": 14, "crop": "1280:720:0:0"}
        args = (frame, ep.work / "seg", True)
        target(ep, {"chapters": [{}]}, 1, 0, {"title": "対談", "clips": [clip]}, *args)
        followed = {**clip, "follow": [[12, "山田"]]}

        # act
        target(ep, {"chapters": [{}]}, 1, 0, {"title": "対談", "clips": [followed]}, *args)

        # assert
        plain, fc = (filters_of(x.cmd) for x in ffmpeg)
        wide, near = (crop_filter(x, 1280, 720) for x in ("1280:720:0:0", "640:360:0:180"))
        assert (fc[:5], fc[5:]) == (
            [
                "[0:v]fps=30:start_time=0,split=2[f0s0][f0s1]",
                f"[f0s0]trim=start_frame=0:end_frame=60,setpts=PTS-STARTPTS,{wide},setsar=1[f0w0]",
                f"[f0s1]trim=start_frame=60,setpts=PTS-STARTPTS,{near},setsar=1[f0w1]",
                "[f0w0][f0w1]concat=n=2[f0]",
                plain[0].replace(f"[0:v]{wide},", "[f0]"),
            ],
            plain[1:],
        )

    @pytest.mark.parametrize(
        ("name", "area", "at", "expected"),
        [
            pytest.param("佐藤", "640:360:640:0", 12, False, id="映さない人の領域"),
            pytest.param("山田", "640:360:0:0", 12, True, id="映す人の領域"),
            pytest.param("佐藤", "640:360:640:180", 12.5, True, id="切り替える時刻"),
        ],
    )
    def test_rebuilds_when_shown_area_or_time_changes(
        self, target, ep, frame, ffmpeg, monkeypatch, name, area, at, expected
    ):
        # arrange
        from digestlib import edit

        monkeypatch.setattr(edit, "dur_of", lambda p: 4.0)
        ep.cfg["speakers"] = {"山田": "640:360:0:180", "佐藤": "640:360:640:180"}
        build = lambda at: target(
            ep,
            {"chapters": [{}]},
            1,
            0,
            {"title": "対談", "clips": [{"start": 10, "end": 14, "follow": [[at, "山田"]]}]},
            frame,
            ep.work / "seg",
            False,
        )
        build(12)
        ep.cfg["speakers"][name] = area

        # act
        _, built = build(at)

        # assert
        assert built == expected

    @pytest.mark.parametrize(
        ("caption", "expected"),
        [
            pytest.param("00:00:11.000 --> 00:00:16.000\n山田: 直した文", False, id="文だけ"),
            pytest.param("00:00:12.500 --> 00:00:16.000\n山田: 文", True, id="話し始める時刻"),
        ],
    )
    def test_rebuilds_when_speaker_changes_in_captions(
        self, target, ep, frame, ffmpeg, monkeypatch, caption, expected
    ):
        # arrange
        from digestlib import edit

        monkeypatch.setattr(edit, "dur_of", lambda p: 8.0)
        ep.root = ep.digest.parent
        ep.cfg["speakers"] = {"山田": "640:360:0:180"}
        topic = {"title": "対談", "clips": [{"start": 8, "end": 16, "follow": "speakers"}]}
        args = (ep, {"chapters": [{}]}, 1, 0, topic, frame, ep.work / "seg", False)
        srt = ep.root / "rec.srt"
        srt.write_text("00:00:11.000 --> 00:00:16.000\n山田: 文", encoding="utf-8")
        target(*args)
        srt.write_text(caption, encoding="utf-8")

        # act
        _, built = target(*args)

        # assert
        assert built == expected
