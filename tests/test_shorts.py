import json
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

SHORT = {
    "name": "any",
    "title": "何と比べても正しい",
    "top": "700:526:148:44",
    "bottom": "278:156:967:44",
    "clips": [{"start": 10, "end": 14, "subs": [[10.5, 13, "比べます"]]}],
}
FACE = {
    "name": "award",
    "title": "受賞のことば",
    "view": "face",
    "clips": [{"start": 10, "end": 14, "subs": [[10.5, 13, "うれしいです"]]}],
}
# 1280x720 の録画で、左右に並ぶ 2 人の領域
SPEAKERS = {"山田": "640:360:0:180", "佐藤": "640:360:640:180"}


def face_with(**clip):
    """FACE の clip に書き足したショート"""
    return {**FACE, "clips": [{**FACE["clips"][0], **clip}]}


def faces_at(*spots, size=100, top=200):
    """10 秒から 0.5 秒おきに調べた顔。spots は顔の中心の x で、None は顔なし"""
    return [
        [10 + i / 2, [] if x is None else [[x - size // 2, top, size, size]]]
        for i, x in enumerate(spots)
    ]


@pytest.fixture
def ep(tmp_path):
    """会議の代わり。録画と digest / work / output の場所だけを持つ"""
    for name in ("digest", "work/win"):
        (tmp_path / name).mkdir(parents=True)
    (tmp_path / "rec.mp4").write_bytes(b"video")
    return SimpleNamespace(
        name="m1",
        root=tmp_path,
        digest=tmp_path / "digest",
        work=tmp_path / "work",
        out=tmp_path / "output",
        video=tmp_path / "rec.mp4",
        fps=24,
        paper="0xffffff",
        cfg={"clean_audio": True, "speakers": SPEAKERS},
        full_ass_head="PlayResX: 1920\nPlayResY: 1080\n",
        need_digest=lambda: None,
        cuts=lambda required: {},
    )


@pytest.fixture
def scan(monkeypatch):
    """faces.py の代わり。found を書き出し、渡された区間を控える"""
    from digestlib import shorts

    state = SimpleNamespace(found={"cuts": [], "faces": faces_at(600, 600)}, spans=[])

    def run(cmd):
        state.spans.append(cmd[4:7])
        Path(cmd[-1]).write_text(json.dumps(state.found), encoding="utf-8")

    monkeypatch.setattr(shorts, "run", run)
    return state


class TestLoadShorts:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import load_shorts

        return load_shorts

    def test_reads_list(self, target, ep):
        # arrange
        (ep.digest / "shorts.yaml").write_text("- {name: any}\n", encoding="utf-8")

        # act
        actual = target(ep)

        # assert
        assert actual == [{"name": "any"}]

    def test_dies_without_file(self, target, ep):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep)

        # assert
        assert "digest/shorts.yaml がない" in str(e.value)


class TestCheckShorts:
    @pytest.fixture
    def target(self, ep):
        from digestlib.shorts import check_shorts

        return lambda shorts, size=(1280, 720): check_shorts(
            ep, shorts, size, lambda c: c.get("subs")
        )

    @pytest.mark.parametrize(
        "short",
        [
            pytest.param(SHORT, id="view を省くと stack"),
            pytest.param({**SHORT, "view": "stack"}, id="stack"),
            pytest.param(FACE, id="face"),
            pytest.param(face_with(focus=0), id="focus"),
            pytest.param(face_with(follow=[[10, "山田"], [12, "all"]]), id="follow"),
        ],
    )
    def test_accepts_valid_short(self, target, short):
        # act
        actual = target([short])

        # assert
        assert actual == ([], [])

    @pytest.mark.parametrize(
        ("shorts", "expected"),
        [
            pytest.param([], "ショートのリストを書く", id="空"),
            pytest.param(["any"], "1 本目が", id="組でない"),
            pytest.param([{**SHORT, "name": "../a"}], "name は半角", id="使えない名前"),
            pytest.param([SHORT, SHORT], "同じ name が 2 つ", id="名前の重複"),
            pytest.param([{**SHORT, "title": ""}], "title(上に出す見出し)がない", id="見出しなし"),
            pytest.param([{**SHORT, "top": "700:526"}], "top は録画(1280x720)", id="領域の形"),
            pytest.param([{**SHORT, "top": "0:526:0:0"}], "top は録画(1280x720)", id="幅が 0"),
            pytest.param(
                [{**SHORT, "bottom": "400:156:967:44"}],
                "bottom は録画(1280x720)",
                id="右にはみ出す",
            ),
            pytest.param(
                [{**SHORT, "bottom": "278:700:967:44"}],
                "bottom は録画(1280x720)",
                id="下にはみ出す",
            ),
            pytest.param(
                [{**SHORT, "clips": [{"start": 1}]}], "clips に start と", id="終わりなし"
            ),
            pytest.param(
                [{**SHORT, "clips": [{"start": 2, "end": 1}]}], "clips に start と", id="時刻が逆"
            ),
            pytest.param([{**FACE, "view": "both"}], "view は stack / face", id="知らない view"),
            pytest.param(
                [{**FACE, "top": "700:526:148:44"}], "face では書かない", id="face に top"
            ),
            pytest.param(
                [{**SHORT, "clips": [{**SHORT["clips"][0], "focus": 0.3}]}],
                "focus は view: face で使う",
                id="stack に focus",
            ),
            pytest.param(
                [face_with(focus=1.2)],
                "0〜1 の数で書く(いまは [1.2])",
                id="focus が画面の外",
            ),
            pytest.param(
                [face_with(focus="左")],
                "0〜1 の数で書く(いまは ['左'])",
                id="focus が数でない",
            ),
            pytest.param(
                [{**SHORT, "clips": [{**SHORT["clips"][0], "follow": "speakers"}]}],
                "follow は view: face で使う",
                id="stack に follow",
            ),
            pytest.param(
                [face_with(focus=0.3, follow=[[10, "山田"]])],
                "focus と follow は書けない",
                id="focus と follow",
            ),
            pytest.param(
                [face_with(follow=[[10, "鈴木"]])],
                "shorts.yaml: award: follow の 鈴木 が",
                id="領域のない話者",
            ),
        ],
    )
    def test_reports_one_error(self, target, shorts, expected):
        # act
        errs, _ = target(shorts)

        # assert
        assert (len(errs), expected in errs[0]) == (1, True)

    @pytest.mark.parametrize(("width", "expected"), [(720, 0), (718, 1)])
    def test_rejects_recording_too_narrow_for_face(self, target, ep, width, expected):
        # arrange
        ep.cfg["speakers"] = {}

        # act
        errs, _ = target([FACE], (width, 1080))

        # assert
        assert len(errs) == expected

    def test_rejects_speaker_area_outside_recording(self, target, ep):
        # arrange
        ep.cfg["speakers"] = {"山田": "640:360:900:180"}

        # act
        errs, _ = target([FACE])

        # assert
        assert (len(errs), "digesta.md: " in errs[0], "山田" in errs[0]) == (1, True, True)

    def test_warns_busy_switching(self, target):
        # arrange
        follow = [[10, "山田"], [11, "佐藤"], [12, "山田"]]

        # act
        errs, warns = target([face_with(follow=follow)])

        # assert
        assert (errs, len(warns), "10〜14 秒で画面が 2 回" in warns[0]) == ([], 1, True)

    @pytest.mark.parametrize(
        ("change", "expected"),
        [
            ({"title": "あ" * 29}, "title が長い"),
            ({"clips": [{"start": 0, "end": 61, "subs": [[0, 1, "a"]]}]}, "61 秒ある"),
            ({"clips": [{"start": 0, "end": 5}]}, "字幕のない clip"),
        ],
    )
    def test_warns_without_stopping(self, target, change, expected):
        # act
        errs, warns = target([{**SHORT, **change}])

        # assert
        assert (errs, len(warns), expected in warns[0]) == ([], 1, True)


class TestClipSubs:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import clip_subs

        return clip_subs

    @pytest.fixture
    def cuts(self):
        late, early = [[12, 14, "後"], [13.5, 19, "外"]], [[9, 12, "前"], [1, 2, "外"]]
        return {
            1: [{"slide": {}}, {"clips": [{"subs": late}]}],
            2: [{"clips": [{"subs": early}, {"start": 0}]}],
        }

    @pytest.mark.parametrize(
        ("own", "expected"),
        [
            pytest.param({}, [[9, 12, "前"], [12, 14, "後"]], id="cuts.yaml から時刻の順に"),
            pytest.param({"subs": [[11, 12, "自前"]]}, [[11, 12, "自前"]], id="clip の字幕を優先"),
            pytest.param({"subs": None}, [], id="字幕なしを明示"),
        ],
    )
    def test_returns_subs_of_clip(self, target, cuts, own, expected):
        # act
        actual = target({"start": 10, "end": 14, **own}, cuts)

        # assert
        assert actual == expected


class TestOneLine:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import one_line

        return one_line

    @pytest.mark.parametrize(
        ("text", "expected"),
        [("表彰\\Nします", "表彰します"), ("unit\ntest を", "unit test を"), ("A\n社", "A社")],
    )
    def test_removes_line_breaks(self, target, text, expected):
        # act
        actual = target(text)

        # assert
        assert actual == expected


class TestFold:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import fold

        return fold

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("なるほど", ["なるほど"], id="1 行に入る"),
            pytest.param(
                "このmock.ANYは一体どうやって作られているのか",
                ["このmock.ANYは一体\\Nどうやって作られているのか"],
                id="単語の途中で折らない",
            ),
            pytest.param(
                "標準ライブラリの中にはmock.ANYというものがありまして",
                ["標準ライブラリの中には", "mock.ANYと\\Nいうものがありまして"],
                id="2 画面に分けるときは長さをそろえる",
            ),
            pytest.param(
                "標準のライブラリの中には、どんな値と比べても必ず等しくなる部品があります",
                ["標準のライブラリの中には、", "どんな値と比べても必ず\\N等しくなる部品があります"],
                id="読点で分ける",
            ),
            pytest.param(
                "はい、今日はですね、標準ライブラリのとても便利な機能をひとつ紹介したあとで、それがどうやって作られているのかを一緒に見ていきたいと思います",
                [
                    "はい、今日はですね、",
                    "標準ライブラリのとても便利な\\N機能をひとつ紹介したあとで、",
                    "それがどうやって\\N作られているのかを",
                    "一緒に見ていきたいと思います",
                ],
                id="3 画面以上",
            ),
            pytest.param("   ", [], id="空白だけ"),
        ],
    )
    def test_breaks_between_phrases(self, target, text, expected):
        # act
        actual = target(text, 16)

        # assert
        assert actual == expected


class TestSplitSub:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import split_sub

        return split_sub

    def test_splits_by_length_without_words(self, target):
        # act
        actual = target("あ" * 64, 10, 20, None)

        # assert
        half = "あ" * 16 + "\\N" + "あ" * 16
        assert actual == [(half, 10, 15, None), (half, 15, 20, None)]

    def test_splits_when_words_are_spoken(self, target):
        # arrange
        first, second = (
            "標準のライブラリの中には、",
            "どんな値と比べても必ず等しくなる部品があります",
        )
        chunks = [(first + " ", 10, 24), (second, 30, 53)]

        # act
        actual = target(first + " " + second, 9.5, 60, chunks)

        # assert
        assert [(x.replace("\\N", ""), a, b, c[0][:2]) for x, a, b, c in actual] == [
            (first, 9.5, 30, ("標", 10)),
            (second, 30, 60, ("ど", 30)),
        ]

    def test_keeps_line_break_in_two_lines(self, target):
        # arrange
        text = "か" * 20

        # act
        ((line, _, _, cells),) = target(text, 0, 20, [(text, 0, 20)])

        # assert
        broken = "か" * 16 + "\\N" + "か" * 4
        assert (line, "".join(x[0] for x in cells), len(cells)) == (broken, broken, 20)


class TestPanel:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import panel

        return panel

    @pytest.mark.parametrize(
        ("crop", "expected"),
        [
            pytest.param("1600:900:0:0", (1080, 608), id="幅いっぱい"),
            pytest.param("500:1000:0:0", (400, 800), id="高さの上限に合わせる"),
        ],
    )
    def test_fits_screen(self, target, crop, expected):
        # act
        actual = target(crop, 800)

        # assert
        assert actual == expected


class TestScenes:
    @pytest.fixture
    def target(self):
        """場面ごとの (始まり, 終わり, 主役の顔の中心の x)"""
        from digestlib.shorts import scenes

        return lambda rows, cuts=(): [
            (lo, hi, [x + w / 2 for _, (x, _, w, _) in faces])
            for lo, hi, faces in scenes({"cuts": list(cuts), "faces": rows}, 10, 13)
        ]

    def test_keeps_one_person_through_scene(self, target):
        # arrange
        mine, other = faces_at(300, 320, 340, 360), faces_at(900, size=150)
        rows = [[at, other[0][1] + me if at == 10.5 else me] for at, me in mine]

        # act
        actual = target(rows)

        # assert
        assert actual == [(10, 13, [300, 320, 340, 360])]

    def test_fills_with_others_while_lead_is_away(self, target):
        # arrange
        lead = faces_at(None, None, 300, 300, None, None, size=200)
        other = faces_at(900, 900, 900, 900, 900, 900)
        rows = [[at, a + b] for (at, a), (_, b) in zip(lead, other, strict=True)]

        # act
        actual = target(rows)

        # assert
        assert actual == [(10, 13, [900, 900, 300, 300, 900, 900])]

    def test_chooses_again_after_cut(self, target):
        # arrange
        big, small = faces_at(300, 300, 300, size=200), faces_at(900, 900, 900, 900, 900, 900)
        rows = [[at, (big[i][1] if i < 3 else []) + b] for i, (at, b) in enumerate(small)]

        # act
        actual = target(rows, cuts=[11.5])

        # assert
        assert actual == [(10, 11.5, [300, 300, 300]), (11.5, 13, [900, 900, 900])]


class TestFraming:
    @pytest.fixture
    def target(self):
        """幅 1280 の録画の 10〜14 秒で、幅 480 の枠を置く位置"""
        from digestlib.shorts import framing, scenes

        return lambda rows, cuts=(): framing(
            scenes({"cuts": list(cuts), "faces": rows}, 10, 14), 480, 1280
        )

    @pytest.mark.parametrize(
        ("spots", "expected"),
        [
            pytest.param([600, 700, 800, 700], [(10, 14, 460)], id="枠の中の動きは追わない"),
            pytest.param([40, 40], [(10, 14, 0)], id="左端で止める"),
            pytest.param([1250, 1250], [(10, 14, 800)], id="右端で止める"),
            pytest.param([None, None], [(10, 14, 400)], id="顔がなければ中央"),
            pytest.param(
                [300, 300, 300, 800, 800, 800],
                [(10, 11.5, 60), (11.5, 14, 560)],
                id="離れたら動かす",
            ),
            pytest.param(
                [300, 300, 300, 800, 300, 300], [(10, 14, 60)], id="1 秒より短い動きは追わない"
            ),
        ],
    )
    def test_places_frame_on_lead(self, target, spots, expected):
        # act
        actual = target(faces_at(*spots))

        # assert
        assert actual == expected

    def test_keeps_position_in_scene_without_faces(self, target):
        # act
        actual = target(faces_at(300, 300, None, None), cuts=[11, 12])

        # assert
        assert actual == [(10, 11, 60), (11, 12, 60), (12, 14, 60)]

    def test_picks_longest_when_every_stay_is_short(self, target):
        # act
        actual = target(faces_at(300, 800, 800), cuts=[11.4])

        # assert
        assert actual == [(10, 11.4, 560), (11.4, 14, 560)]


class TestCropX:
    @pytest.fixture
    def target(self):
        """344.6 秒から始まる clip の n コマ目で、枠の左端がどこにあるか"""
        from digestlib.shorts import crop_x

        def call(frames, cuts, fps, n):
            funcs = {
                "gte": lambda a, b: a >= b,
                "clip": lambda x, lo, hi: min(max(x, lo), hi),
            }
            return eval(crop_x(frames, cuts, fps), funcs, {"t": n / fps})

        return call

    @pytest.mark.parametrize("fps", [24, 30])
    def test_switches_on_first_frame_of_scene(self, target, fps):
        # arrange
        cuts = [round(344.6 + n / fps, 3) for n in range(1, fps)]
        edges = [344.6, *cuts, 346]
        frames = [(a, b, i * 10) for i, (a, b) in enumerate(pairwise(edges))]

        # act
        actual = [target(frames, cuts, fps, n) for n in range(fps)]

        # assert
        assert actual == [n * 10 for n in range(fps)]

    def test_slides_within_scene(self, target):
        # arrange
        frames = [(344.6, 346.6, 100), (346.6, 350, 40)]

        # act
        actual = [round(target(frames, [], 24, n)) for n in (0, 47, 54, 60, 90)]

        # assert
        assert actual == [100, 100, 68, 40, 40]


class TestFaceCrop:
    @pytest.fixture
    def target(self, ep, scan):
        from digestlib.shorts import face_crop

        return lambda clip, subs=(), force=False: face_crop(
            ep, {"start": 10, "end": 14, **clip}, (1280, 720), subs, force
        )

    @pytest.mark.parametrize(("focus", "left"), [(0.3, 144), (0, 0), (1, 800)])
    def test_fixes_frame_at_focus_without_scan(self, target, scan, focus, left):
        # act
        actual = target({"focus": focus})

        # assert
        assert (actual, scan.spans) == ((f"480:720:{left}:0", []), [])

    def test_crops_around_face(self, target, scan):
        # act
        actual = target({})

        # assert
        assert (actual, scan.spans) == (("480:720:'360':0", []), [["10.000", "14.000", 24]])

    @pytest.mark.parametrize(("force", "expected"), [(False, 1), (True, 2)])
    def test_scans_again_only_when_forced(self, target, scan, force, expected):
        # arrange
        target({})

        # act
        target({}, force=force)

        # assert
        assert len(scan.spans) == expected

    @pytest.mark.parametrize(
        ("faces", "cuts", "subs", "expected"),
        [
            pytest.param(faces_at(None), [], [], "顔が見つからない", id="顔なし"),
            pytest.param(
                faces_at(300, 300, 800, 800), [], [], "枠が 1 回動く", id="4 秒の間に動く"
            ),
            pytest.param(faces_at(600, top=400), [], ["字幕"], "顔が字幕に掛かる", id="顔が低い"),
        ],
    )
    def test_notes_what_to_check(self, target, scan, faces, cuts, subs, expected):
        # arrange
        scan.found = {"cuts": cuts, "faces": faces}

        # act
        _, notes = target({}, subs)

        # assert
        assert (len(notes), expected in notes[0]) == (1, True)

    @pytest.mark.parametrize(
        ("faces", "cuts", "subs"),
        [
            pytest.param(faces_at(300, 300, 800, 800), [11], [], id="場面が替わって動く"),
            pytest.param(faces_at(600, top=400), [], [], id="顔が低いが字幕がない"),
            pytest.param(faces_at(600, top=380), [], ["字幕"], id="顔が字幕より上"),
        ],
    )
    def test_notes_nothing(self, target, scan, faces, cuts, subs):
        # arrange
        scan.found = {"cuts": cuts, "faces": faces}

        # act
        _, notes = target({}, subs)

        # assert
        assert notes == []


class TestFollowCrop:
    @pytest.fixture
    def target(self):
        """領域と、調べた顔から決めた枠"""
        from digestlib.shorts import follow_crop

        return lambda area, faces: follow_crop(area, {"faces": faces})[0]

    @pytest.mark.parametrize(
        ("faces", "expected"),
        [
            pytest.param(faces_at(300, 320, 600), "240:360:200:180", id="顔の位置の中央値"),
            pytest.param(faces_at(20), "240:360:0:180", id="左の端"),
            pytest.param(faces_at(630), "240:360:400:180", id="右の端"),
            pytest.param(faces_at(None), "240:360:200:180", id="顔なしは領域の中央"),
            pytest.param(faces_at(640), "240:360:200:180", id="隣の領域の顔は見ない"),
            pytest.param(faces_at(300, top=0), "240:360:200:180", id="領域の上の顔は見ない"),
            pytest.param(
                [[10, [[250, 200, 100, 100], [500, 200, 50, 50]]]],
                "240:360:180:180",
                id="大きいほうの顔",
            ),
        ],
    )
    def test_places_frame_in_area(self, target, faces, expected):
        # act
        actual = target(SPEAKERS["山田"], faces)

        # assert
        assert actual == expected

    def test_keeps_width_of_narrow_area(self, target):
        # act
        actual = target("200:360:100:180", faces_at(120))

        # assert
        assert actual == "200:300:100:210"


class TestFaceScreen:
    @pytest.fixture
    def target(self, ep, scan):
        """10〜14 秒の clip の (フィルタ, 注意)"""
        from digestlib.shorts import face_screen

        return lambda subs=(), **clip: face_screen(
            ep, {"start": 10, "end": 14, **clip}, 0, (1280, 720), subs, False
        )

    def test_fills_screen_below_title(self, target):
        # act
        fc, _ = target(focus=0.5)

        # assert
        place = "crop=480:720:400:0,scale=1080:1620:", "pad=1080:1920:0:300:"
        assert [x in fc[0] for x in place] == [True, True]

    def test_switches_between_speakers_and_whole_recording(self, target, scan):
        # act
        fc, notes = target(follow=[[10, "山田"], [11, "all"], [12.5, "佐藤"]])

        # assert
        graph = ";".join(fc)
        actual = {
            "parts": [
                "trim=start_frame=0:end_frame=24,setpts=PTS-STARTPTS,crop=240:360:400:180,"
                in graph,
                "trim=start_frame=24:end_frame=60,setpts=PTS-STARTPTS,"
                "scale=1080:1620:force_original_aspect_ratio=decrease:" in graph,
                "trim=start_frame=60,setpts=PTS-STARTPTS,crop=240:360:840:180," in graph,
            ],
            "below_title": "pad=1080:1920:0:300:" in fc[-1],
            "notes": notes,
            "scans": len(scan.spans),
        }
        expected = {
            "parts": [True, True, True],
            "below_title": True,
            "notes": ["佐藤 の領域に顔が見つからないので、領域の中央で切った"],
            "scans": 1,
        }
        assert actual == expected

    def test_shows_whole_recording_without_scan(self, target, scan):
        # act
        _, notes = target(follow=[[10, "all"]])

        # assert
        assert (notes, scan.spans) == ([], [])

    @pytest.mark.parametrize(
        ("top", "subs", "expected"),
        [
            pytest.param(330, ["字幕"], 1, id="字幕に掛かる"),
            pytest.param(330, [], 0, id="字幕がない"),
            pytest.param(300, ["字幕"], 0, id="字幕より上"),
        ],
    )
    def test_notes_face_behind_subs(self, target, scan, top, subs, expected):
        # arrange
        scan.found = {"cuts": [], "faces": faces_at(300, top=top)}

        # act
        _, notes = target(subs, follow=[[10, "山田"]])

        # assert
        assert ["山田 の顔が字幕に掛かる" in x for x in notes] == [True] * expected


class TestDraw:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import draw

        return draw

    def test_stacks_two_areas_with_title_and_subs(self, target, ep):
        # arrange
        ep.cfg["clean_audio"] = False
        words = [[11, 12, "比べ"], [12, 13, "ます"]]
        (ep.work / "win/10.json").write_text(json.dumps([{"words": words}]), encoding="utf-8")
        second = {"start": 30, "end": 32, "subs": [[30, 31, "要約の文"], [32.5, 33, "外"]]}
        short = {**SHORT, "clips": [*SHORT["clips"], second]}

        # act
        ass, inputs, fc, d = target(ep, short, {})

        # assert
        at = "Full,,0,0,0,,{\\pos(500,1197)}"
        color = "{\\1c&H3CE1FF&\\2c&HFFFFFF&}"
        sung = "{\\k50}{\\kf50}比{\\kf50}べ{\\kf50}ま{\\kf50}す"
        expected = {
            "ass": [
                "PlayResX: 1080",
                "PlayResY: 1920",
                f"Dialogue: 0,0:00:00.50,0:00:03.00,{at}{color}{sung}",
                f"Dialogue: 0,0:00:04.00,0:00:05.00,{at}要約の文",
                "Dialogue: 1,0:00:00.00,0:00:06.00,Sub,Topic,0,0,0,,{\\pos(540,190)\\fs66\\b1}何と比べても正しい",
            ],
            "starts": ["10.000", "30.000"],
            "panels": [True, True, True, True, True],
            "length": 6,
        }
        actual = {
            "ass": ass.splitlines(),
            "starts": [x for before, x in pairwise(inputs) if before == "-ss"],
            "panels": [
                "crop=700:526:148:44,scale=1080:812:" in fc,
                "crop=278:156:967:44,scale=1080:606:" in fc,
                "overlay=(W-w)/2:300:" in fc,
                "drawbox=y=1112:h=170:" in fc,
                "overlay=(W-w)/2:1282:" in fc,
            ],
            "length": d,
        }
        assert actual == expected

    def test_puts_subs_on_given_screen(self, target, ep):
        # act
        ass, _, fc, _ = target(ep, FACE, {}, [["[0:v]null[v0]"]])

        # assert
        sub = "Dialogue: 0,0:00:00.50,0:00:03.00,Full,,0,0,0,,{\\pos(500,1440)}うれしいです"
        assert (ass.splitlines()[2], fc.startswith("[0:v]null[v0];")) == (sub, True)


class TestDrawLooseMatch:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import draw

        return draw

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param("これは何が来てもTrueです", True, id="英語の綴りに直した字幕"),
            pytest.param("比較の結果はいつも同じ", False, id="要約した字幕"),
        ],
    )
    def test_colors_reworded_sub_only(self, target, ep, text, expected):
        # arrange
        words = [[10, 12, "これは何が来ても"], [12, 13, "トゥルー"], [13, 13.5, "です"]]
        (ep.work / "win/10.json").write_text(json.dumps([{"words": words}]), encoding="utf-8")
        short = {**SHORT, "clips": [{"start": 10, "end": 14, "subs": [[10, 13.5, text]]}]}

        # act
        ass, *_ = target(ep, short, {})

        # assert
        assert ("\\kf" in ass) is expected


class TestCmdShort:
    @pytest.fixture
    def target(self):
        from digestlib.shorts import cmd_short

        return cmd_short

    @pytest.fixture
    def built(self, ep, monkeypatch):
        """ffmpeg を使う処理の代わり。書き出した名前と、検査した長さを控える"""
        from digestlib import shorts

        calls = []
        (ep.digest / "shorts.yaml").write_text(
            yaml.safe_dump([SHORT, {**SHORT, "name": "two"}], allow_unicode=True), encoding="utf-8"
        )

        def encode(ep, seg, order, mix, graph, vmap, total, out):
            calls.append(order[0])
            Path(out).write_bytes(order[0].encode())

        monkeypatch.setattr(shorts, "frame_size", lambda v: (1280, 720))
        monkeypatch.setattr(shorts, "ensure_libass", lambda: None)
        monkeypatch.setattr(shorts, "sync_lib", lambda ep, with_episode: None)
        monkeypatch.setattr(shorts, "write_seg", lambda *a: None)
        monkeypatch.setattr(
            shorts, "join_voice", lambda ep, seg, order: ("voice.wav", 4.0, [96], [(0, 1, "字幕")])
        )
        monkeypatch.setattr(shorts, "encode", encode)
        monkeypatch.setattr(shorts, "check_audio", lambda f, total: calls.append(total))
        return calls

    def test_writes_every_short(self, target, ep, built, capsys):
        # act
        target(ep, SimpleNamespace(args=[], force=False))

        # assert
        actual = (built, sorted(f.name for f in ep.out.iterdir()))
        names = [f"m1_short_{n}.{x}" for n in ("any", "two") for x in ("mp4", "srt", "vtt")]
        assert actual == (["any", 4.0, "two", 4.0], names)

    @pytest.mark.parametrize(
        ("force", "expected"), [(False, ["two", 4.0]), (True, ["two", 4.0, "two", 4.0])]
    )
    def test_rebuilds_named_short_only_when_forced(self, target, ep, built, force, expected):
        # arrange
        target(ep, SimpleNamespace(args=["two"], force=False))

        # act
        target(ep, SimpleNamespace(args=["two"], force=force))

        # assert
        assert built == expected

    def test_dies_on_unknown_name(self, target, ep, built):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(args=["three"], force=False))

        # assert
        assert ("three(あるのは any / two)" in str(e.value), built) == (True, [])

    def test_prints_notes_of_face_after_build(self, target, ep, built, monkeypatch, capsys):
        # arrange
        (ep.digest / "shorts.yaml").write_text(
            yaml.safe_dump([FACE], allow_unicode=True), encoding="utf-8"
        )
        monkeypatch.setattr(
            "digestlib.shorts.run",
            lambda cmd: Path(cmd[-1]).write_text('{"cuts": [], "faces": []}', encoding="utf-8"),
        )

        # act
        target(ep, SimpleNamespace(args=[], force=False))

        # assert
        movie, note = capsys.readouterr().out.splitlines()
        actual = (built, movie.split("/")[-1], note.split("、")[0])
        expected = "注意: award の 10〜14 秒: 顔が見つからないので"
        assert actual == (["award", 4.0], "m1_short_award.mp4(0:04.00)", expected)
