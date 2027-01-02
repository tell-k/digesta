from types import SimpleNamespace

import pytest
import yaml

EPISODE = {"chapters": [{"title": "導入", "color": "teal"}]}
CUTS = [
    {
        "chapter": 1,
        "topics": [{"title": "話題", "slide": {"heading": "売上は伸びた", "points": ["a"]}}],
    }
]
NARRATION = "## opening\nこんにちは\n## ch1\n章です\n## t1-1\n話です\n"
PLAN_ALL = """\
注意: cuts.yaml: 2章の切り抜きがない(カードだけの章になる)
   0:00.00  opening      3.1s*
   0:03.11  ch1          2.8s*
   0:05.89  t10         15.0s
   0:20.89  t11_0        1.7s* text
   0:22.62  t11_1        1.9s* html
   0:24.56  t12          2.1s* text
   0:26.64  recap1       2.9s*
   0:29.53  ch2          2.8s*
   0:32.31  ending       3.3s*
   0:35.57  outro        4.8s*
見出しの列(続けて読んで、話が飛ばないか確かめる):
  t1-2.1   売上は伸びた
  t1-2.2   (見出しなし)
  t1-3     売上は伸びた
見積もり: 全体 0:40.33(本編 0:20.75、カード 0:19.58)。* は音声未生成のため文字数からの推定(±15%)
ナレーション: 1 倍速、原稿 25 字(1 分で約 372 字)
目標 2:00.00 との差: 1:19.67 短い(原稿なら約 494 字を足す)
注意 1 件(上に表示)。誤りはなし。video を実行できる
"""
PLAN_FULL = """\
注意: narration.md: 「## t1-1」がない(このカードは無音になる)
注意: グラレコ画像がまだないので、ending カードは入らない(先に image を実行する)
   0:00.00  t10          5.2s* text
見出しの列(続けて読んで、話が飛ばないか確かめる):
  t1-1     売上は伸びた
見積もり: 全体 0:05.20(本編 0:05.20、カード 0:00.00)。* は音声未生成のため文字数からの推定(±15%)
ナレーション: 1 倍速、原稿 1 字(1 分で約 372 字)
注意 1 件(上に表示)。誤りはなし。video を実行できる
"""
PLAN_FOLLOW = [
    "   0:05.89  t10         30.0s",
    "   0:05.89    録画 100 秒から all",
    "   0:10.39    録画 104.5 秒から 山田",
    "   0:25.89    録画 200 秒から 山田",
]
PLAN_CLIPS = """\
   0:00.00  opening      3.1s*
   0:03.11  ch1          2.8s*
   0:05.89  t10         10.0s
見積もり: 全体 0:15.89(本編 0:10.00、カード 0:05.89)。* は音声未生成のため文字数からの推定(±15%)
ナレーション: 1 倍速、原稿 8 字(1 分で約 372 字)
目標 0:15.90 との差: ほぼ同じ
誤り・注意なし。video を実行できる
"""


@pytest.fixture
def meeting(tmp_path, monkeypatch):
    """会議のフォルダを作って Ep を返す。スタイルのフォルダは空にして、イラスト名の検査を止めておく"""

    def make(episode=None, cuts=None, narration=None, settings=None):
        from digestlib.common import Ep

        monkeypatch.delenv("DIGESTA_STYLES_PATH", raising=False)
        root = tmp_path / "proj/m1"
        (root / "digest").mkdir(parents=True)
        if settings:
            (root / "digesta.md").write_text(
                "---\n" + yaml.safe_dump(settings, allow_unicode=True) + "---\n", encoding="utf-8"
            )
        for name, data in (("episode.yaml", episode), ("cuts.yaml", cuts)):
            if data is not None:
                text = data if isinstance(data, str) else yaml.safe_dump(data, allow_unicode=True)
                (root / "digest" / name).write_text(text, encoding="utf-8")
        if narration is not None:
            (root / "digest/narration.md").write_text(narration, encoding="utf-8")
        ep = Ep(root)
        ep.style_dir = tmp_path / "style"
        ep.style_dir.mkdir()
        return ep

    return make


@pytest.fixture
def diagram(monkeypatch):
    """check_diagram の代わり。bad を付けたスライドだけ、誤りと警告を 1 つずつ返す"""
    from digestlib import check

    monkeypatch.setattr(
        check, "check_diagram", lambda sl: (["E"], ["W"]) if sl.get("bad") else ([], [])
    )


@pytest.fixture
def chromium(monkeypatch):
    """ブラウザの代わり。names に登録済みのイラスト名か、送出する例外を渡す"""

    def fake(names):
        from digestlib import check

        log = {"closed": [], "offline": None, "source": None}

        def evaluate(source):
            log["source"] = source
            if isinstance(names, Exception):
                raise names
            return names

        pg = SimpleNamespace(
            context=SimpleNamespace(set_offline=lambda on: log.update(offline=on)),
            evaluate=evaluate,
        )
        b = SimpleNamespace(close=lambda: log["closed"].append("browser"))
        p = SimpleNamespace(stop=lambda: log["closed"].append("playwright"))
        monkeypatch.setattr(check, "browser", lambda: (p, b, pg))
        return log

    return fake


class TestCmdFrames:
    @pytest.fixture
    def target(self):
        from digestlib.check import cmd_frames

        return cmd_frames

    @pytest.fixture
    def ffmpeg(self, monkeypatch):
        """ffmpeg と ffprobe の代わり。どの区切りも 5 秒とし、抜いた時刻を記録して 480x270 の画像を書く"""
        from digestlib import check, common
        from PIL import Image

        seeks = []

        def run(cmd):
            seeks.append(cmd[4])
            Image.new("RGB", (480, 270), "gray").save(cmd[-1])

        monkeypatch.setattr(common, "run", run)
        monkeypatch.setattr(check, "dur_of", lambda f: 5.0)
        return seeks

    def test_dies_when_video_is_not_built(self, target, meeting):
        # arrange
        ep = meeting()

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(all=False))

        # assert
        assert str(e.value) == "エラー: 先に video を実行する"

    def test_puts_frames_of_cards_cuts_and_overlays_on_one_sheet(
        self, target, meeting, ffmpeg, capsys
    ):
        # arrange
        from PIL import Image

        telop = [{"at": 2, "text": "前", "d": 1}, {"at": 9, "text": "後", "d": 1}]
        topic = {"title": "話題", "clips": [{"start": 0, "end": 10}], "telop": telop}
        ep = meeting(cuts=[{"chapter": 1, "topics": [topic]}])
        ep.need_digest()
        (ep.work / "seg").mkdir()
        (ep.work / "seg/list.txt").write_text(
            "file 'c_opening.mkv'\nfile 't10.mkv'\n", encoding="utf-8"
        )
        (ep.work / "timeline.txt").write_text(
            "  0:00.00  c_opening (5.00s)\n  0:05.00  t10 (5.00s)\n", encoding="utf-8"
        )
        (ep.work / "frames_sheet").mkdir()
        (ep.work / "frames_sheet/old.png").write_bytes(b"old")

        # act
        target(ep, SimpleNamespace(all=True))

        # assert
        expected = {
            "seeks": ["3.00", "1.50", "3.80", "2.50"],
            "size": (1920, 290),
            "tmp": False,
            "out": f"4 フレーム → {ep.work / 'frames.png'}",
        }
        actual = {
            "seeks": ffmpeg,
            "size": Image.open(ep.work / "frames.png").size,
            "tmp": (ep.work / "frames_sheet").exists(),
            "out": capsys.readouterr().out.split("(")[0],
        }
        assert expected == actual

    def test_takes_only_first_frame_of_cut_without_all(self, target, meeting, ffmpeg):
        # arrange
        ep = meeting()
        ep.need_digest()
        (ep.work / "seg").mkdir()
        (ep.work / "seg/list.txt").write_text("file 't10.mkv'\n", encoding="utf-8")

        # act
        target(ep, SimpleNamespace(all=False))

        # assert
        assert ffmpeg == ["1.50"]

    def test_takes_frame_right_after_each_switch(self, target, meeting, ffmpeg):
        # arrange
        clip = {"start": 10, "end": 20, "follow": [[10, "山田"], [12, "佐藤"], [14.9, "all"]]}
        ep = meeting(cuts=[{"chapter": 1, "topics": [{"title": "対談", "clips": [clip]}]}])
        ep.need_digest()
        (ep.work / "seg").mkdir()
        (ep.work / "seg/list.txt").write_text("file 't10.mkv'\n", encoding="utf-8")

        # act
        target(ep, SimpleNamespace(all=False))

        # assert
        assert ffmpeg == ["1.50", "2.10"]


class TestIconRefs:
    @pytest.fixture
    def target(self):
        from digestlib.check import icon_refs

        return icon_refs

    def test_yields_icons_with_decorative_ones(self, target):
        # arrange
        data = [
            {
                "icon": "a",
                "x": {"icon": ""},
                "icons": ["b", "c"],
                "face": ["d", "e"],
                "deco": ["f"],
                "none": {"icons": None},
            }
        ]

        # act
        actual = list(target(data, "e", True))

        # assert
        expected = [
            ("e[0].icon", "a"),
            ("e[0].icons[0]", "b"),
            ("e[0].icons[1]", "c"),
            ("e[0].face[0]", "d"),
            ("e[0].deco[0]", "f"),
        ]
        assert expected == actual

    def test_skips_decorative_ones_when_style_does_not_draw_them(self, target):
        # act
        actual = list(target({"face": ["d"], "deco": ["f"]}, "e", False))

        # assert
        assert actual == []

    def test_raises_when_icons_is_not_list(self, target):
        # act
        with pytest.raises(ValueError) as e:
            list(target({"icons": "a"}, "e", False))

        # assert
        assert str(e.value) == "e.icons はイラスト名のリストで指定する"


class TestCheckIcons:
    @pytest.fixture
    def target(self):
        from digestlib.check import check_icons

        return check_icons

    def test_returns_nothing_when_style_has_no_icons(self, target, meeting):
        # act
        actual = target(meeting(), {"icons": ["a"]}, [])

        # assert
        assert actual == []

    def test_returns_nothing_when_no_icon_is_used(self, target, meeting):
        # arrange
        ep = meeting()
        (ep.style_dir / "doodle.js").write_text("const ICONS = {};", encoding="utf-8")

        # act
        actual = target(ep, {"title": "t"}, [])

        # assert
        assert actual == []

    def test_reports_unregistered_icons(self, target, meeting, chromium):
        # arrange
        ep = meeting()
        (ep.style_dir / "doodle.js").write_text("const ICONS = {};", encoding="utf-8")
        (ep.digest / "icons.js").write_text("ICONS.own = () => 1;", encoding="utf-8")
        log = chromium(["own", "cat"])

        # act
        actual = target(ep, {"deco": ["own", "dog"]}, [{"topics": [{"icon": "bird"}]}])

        # assert
        expected = {
            "errs": [
                "episode.yaml.deco[1]: イラスト「dog」は doodle と icons.js に未登録",
                "cuts.yaml[0].topics[0].icon: イラスト「bird」は doodle と icons.js に未登録",
            ],
            "source": True,
            "offline": True,
            "closed": ["browser", "playwright"],
        }
        actual = {
            "errs": actual,
            "source": "const ICONS = {};\n;\nICONS.own = () => 1;" in log["source"],
            "offline": log["offline"],
            "closed": log["closed"],
        }
        assert expected == actual

    def test_reports_failure_of_browser(self, target, meeting, chromium):
        # arrange
        ep = meeting()
        (ep.style_dir / "pict.js").write_text("const ICONS = {};", encoding="utf-8")
        log = chromium(RuntimeError("boom"))

        # act
        actual = target(ep, {"deco": ["own"], "icon": "dog"}, [])

        # assert
        expected = (
            ["pict.js / icons.js のイラスト名を読み取れない: boom"],
            ["browser", "playwright"],
        )
        assert expected == (actual, log["closed"])


class TestCheckTexts:
    @pytest.fixture
    def target(self):
        from digestlib.check import check_texts

        return check_texts

    def test_returns_nothing_for_valid_texts(self, target, meeting):
        # act
        actual = target(meeting(EPISODE, CUTS, NARRATION))

        # assert
        assert actual == ([], [])

    def test_reports_missing_files(self, target, meeting):
        # act
        actual = target(meeting())

        # assert
        assert actual == (["episode.yaml がない", "cuts.yaml がない"], [])

    def test_reports_line_of_broken_yaml(self, target, meeting):
        # act
        actual = target(meeting("a: b: c", CUTS))

        # assert
        expected = (
            [
                (
                    "episode.yaml 1 行目: YAML として読めない(mapping values are not allowed here)。"
                    "「: 」や「 #」を含む文は引用符で囲む"
                )
            ],
            [],
        )
        assert expected == actual

    def test_reports_broken_yaml_without_line(self, target, meeting):
        # act
        errs, _ = target(meeting(EPISODE, "a: \x07"))

        # assert
        expected = "cuts.yaml: YAML として読めない(unacceptable character #x0007"
        assert expected == errs[0][: len(expected)]

    def test_requires_credit_and_outro_for_council(self, target, meeting):
        # act
        actual = target(meeting(EPISODE, CUTS, NARRATION, {"genre": "council"}))

        # assert
        expected = (
            [
                "council では digesta.md の credit に映像の出典が必要",
                "council では episode.yaml の outro が必要(全画面では full_cards にも outro を含める)",
            ],
            [],
        )
        assert expected == actual

    def test_reports_problems_of_chapter(self, target, meeting):
        # arrange
        recap = [
            {"text": "<b>" + "い" * 25 + "</b>"},
            {"text": "売上 #1"},
            {"text": "c"},
            {"text": "d"},
        ]
        episode = {
            "chapters": [{"title": "あ" * 21, "color": "red", "recap": recap}],
            "outro": {"board": {"roles": [{"name": "A"}, {"name": "B"}, {"name": "C"}]}},
        }

        # act
        actual = target(meeting(episode, {}), narration=False)

        # assert
        expected = (
            ["episode.yaml: 1章の color が不正(red)"],
            [
                "episode.yaml: 1章の title が長い(21字)。短い呼び名を title に、正式名を sub に",
                "episode.yaml: 1章のまとめ「いいいいいいいいいいいい…」が長い(25字。目安 22 字)",
                "episode.yaml: 1章のまとめに「 #」がある。引用符で囲んでいないと、そこから後ろが消える",
                "episode.yaml: 1章のまとめが 4 項目(3 項目まで)",
                (
                    "episode.yaml: outro の roles が 3 つ(2 つまで)。3 つ目以降(C)は表示されない。"
                    "担当ごとにまとめて 2 つに収め、残りは text に書く"
                ),
                "cuts.yaml: 1章の切り抜きがない(カードだけの章になる)",
            ],
        )
        assert expected == actual

    def test_reports_problems_of_compact(self, target, meeting):
        # arrange
        topic = {
            "title": "授与",
            "clips": [{"start": 10, "end": 30}],
            "lower_third": [{"at": 12, "name": "山田"}, {"at": 20, "name": "鈴木"}],
        }
        chapters = [*EPISODE["chapters"], {"title": "閉式", "color": "blue"}]
        ep = meeting(
            {"chapters": chapters}, [{"chapter": 1, "topics": [topic]}], settings={"compact": True}
        )
        (ep.root / "rec.mp4").write_bytes(b"mp4")

        # act
        actual = target(ep, narration=False)

        # assert
        expected = (
            [],
            [
                "episode.yaml: compact では章ごとのまとめが出ない。全体のまとめを summary に書く",
                "cuts.yaml: 2章の切り抜きがない(章が動画に出ない)",
                (
                    "cuts.yaml: 1章「授与」の 12秒の重ね表示が、冒頭 4.3 秒の章の帯と重なるかもしれない。"
                    "後ろへずらす"
                ),
            ],
        )
        assert expected == actual

    def test_requires_style_that_draws_summary(self, target, meeting):
        # arrange
        ep = meeting(
            {**EPISODE, "summary": {"recap": [{"text": "い" * 25}]}},
            CUTS,
            settings={"compact": True},
        )
        (ep.style_dir / "cards.html").write_text("EP.chapters", encoding="utf-8")

        # act
        actual = target(ep, narration=False)

        # assert
        expected = (
            [
                "スタイル doodle の cards.html が全体のまとめに対応していない(references/styles.md の cards.html)"
            ],
            ["episode.yaml: 全体のまとめ「いいいいいいいいいいいい…」が長い(25字。目安 22 字)"],
        )
        assert expected == actual

    @pytest.mark.parametrize(
        ("karaoke", "expected"),
        [
            (False, []),
            (
                True,
                [
                    (
                        "cuts.yaml: 1章「授与」に karaoke で光らせられない字幕が 3 件ある"
                        "(12秒「功績をたたえる…」、15.5秒「拍手…」、41秒「閉会します…」)。"
                        "語の時刻がなければ asr.py windows <会議> 9-20 40-51 --asr で起こす。"
                        "話した言葉と違う文(要約など)なら、このままでよい"
                    )
                ],
            ),
        ],
    )
    def test_reports_subtitles_without_word_times(self, target, meeting, karaoke, expected):
        # arrange
        first = [[10, 12, "表彰します"], [12, 15, "功績をたたえる"], [15.5, 19, "拍手"]]
        clips = [
            {"start": 9.9, "end": 19.5, "subs": first},
            {"start": 40, "end": 50.1, "subs": [[41, 43, "閉会します"]]},
        ]
        ep = meeting(
            EPISODE,
            [{"chapter": 1, "topics": [{"title": "授与", "clips": clips}]}],
            settings={"karaoke": karaoke},
        )
        (ep.root / "rec.mp4").write_bytes(b"mp4")
        (ep.work / "win").mkdir(parents=True)
        (ep.work / "win/10.json").write_text(
            '[{"words": [[10, 11, "表彰"], [11, 12, "します"], [12, 15, "ありがとう"]]}]',
            encoding="utf-8",
        )

        # act
        actual = target(ep, narration=False)

        # assert
        assert actual == ([], expected)

    def test_reports_mismatch_of_chapters_and_narration(self, target, meeting):
        # act
        actual = target(meeting({"chapters": []}, [{"chapter": 2}], "## ch1\n章です\n"))

        # assert
        expected = (
            [
                "episode.yaml: chapters がない",
                "cuts.yaml: chapter 2 は episode.yaml にない(章は 0 つ)",
            ],
            [
                "narration.md: 「## opening」がない(このカードは無音になる)",
                "narration.md: 「## ch1」に対応するカードがない(読まれない)",
            ],
        )
        assert expected == actual

    def test_checks_fx_and_quote_for_council(self, target, meeting):
        # arrange
        telop = [
            {"at": 1, "text": "賛成", "style": "quote", "d": 0.5},
            {"at": 2, "text": "反対", "style": "quote", "d": 1},
            {"at": 6, "text": "要点", "style": "impact"},
        ]
        topic = {
            "title": "質疑",
            "fx": {"vignette": True},
            "clips": [{"start": 0, "end": 10, "subs": [[0, 5, "賛成します"]]}],
            "telop": telop,
        }
        episode = {"chapters": [{"title": "審議", "color": "blue"}], "outro": {"text": "終"}}
        ep = meeting(
            episode,
            [{"chapter": 1, "topics": [topic]}],
            "## opening\nあ\n## ch1\nい\n## outro\nう\n",
            {"genre": "council", "credit": "出典: 議会中継"},
        )

        # act
        actual = target(ep)

        # assert
        expected = (
            [
                "cuts.yaml: 1章「質疑」: council では話題・clip の fx は使用不可",
                "cuts.yaml: 1章「質疑」に clips があるが、録画がない(録画がないなら slide で書く)",
            ],
            ["council: 2.0秒の quote「反対」がその時刻の字幕にない"],
        )
        assert expected == actual

    def test_reports_wrong_shape_of_topics(self, target, meeting):
        # arrange
        topics = [
            {"title": "あ" * 15, "fx": {}, "slide": {"heading": "売上は伸びた"}},
            {"title": "空"},
            {"title": "両方", "slide": "文字だけ", "slides": "x"},
        ]

        # act
        actual = target(meeting(EPISODE, [{"chapter": 1, "topics": topics}]), narration=False)

        # assert
        expected = (
            [
                f"cuts.yaml: 1章「{'あ' * 15}」: join / fx は clips の話題に指定する",
                "cuts.yaml: 1章「空」に clips も slide も slides もない",
                "cuts.yaml: 1章「両方」に clips / slide / slides が2つ以上ある(どれか1つ)",
                "cuts.yaml: 1章「両方」の slides がリストになっていない",
                "cuts.yaml: 1章「両方」の slide に heading も points もない",
            ],
            [f"cuts.yaml: 1章「{'あ' * 15}」の題名が長い(目安 12 字)"],
        )
        assert expected == actual

    def test_reports_problems_of_single_slide(self, target, meeting, diagram):
        # arrange
        topics = [
            {"title": "型", "slide": {"heading": {"a": 1}, "label": [1], "points": {"x": 1}}},
            {"title": "図", "slide": {"kind": "flow", "bad": True}},
        ]

        # act
        actual = target(meeting(EPISODE, [{"chapter": 1, "topics": topics}]), narration=False)

        # assert
        expected = (
            [
                "cuts.yaml: 1章「型」の slide.points が箇条書き(リスト)になっていない",
                (
                    "cuts.yaml: 1章「型」の slide の label、heading、points の 1 個目 が文字列でない"
                    "(「: 」を含むなら引用符で囲む)"
                ),
                "cuts.yaml: 1章「図」の slide: E",
            ],
            ["cuts.yaml: 1章「図」の slide: W"],
        )
        assert expected == actual

    def test_reports_problems_of_slides(self, target, meeting, diagram):
        # arrange
        slides = [
            "文字列",
            {"kind": "nope"},
            {"kind": "text"},
            {"kind": "shot"},
            {"kind": "shot", "image": "none.png", "url": "https://example.com"},
            {"kind": "shot", "image": "ok.png", "url": "https://example.com"},
            {"kind": "image", "image": "ok.png"},
            {"kind": "image", "image": "ok.png", "source": "出典"},
            {"kind": "flow", "bad": True},
            {"kind": "marks", "marks": {"image": "none.png"}},
            {"kind": "marks", "marks": {"image": "ok.png"}},
            {"kind": "html"},
            {"kind": "html", "html": "none.html"},
            {"kind": "html", "html": "ok.html"},
            {"heading": "見出し", "label": [1], "points": ["a", {"b": "c"}]},
        ]
        ep = meeting(EPISODE, [{"chapter": 1, "topics": [{"title": "束", "slides": slides}]}])
        (ep.digest / "ok.png").write_bytes(b"png")
        (ep.digest / "ok.html").write_text("<p>ok</p>", encoding="utf-8")

        # act
        errs, warns = target(ep, narration=False)

        # assert
        from digestlib.slides import SLIDE_KINDS

        where = "cuts.yaml: 1章「束」の slides の "
        expected = (
            [
                "1 枚目が辞書になっていない",
                f"2 枚目: kind は {' / '.join(SLIDE_KINDS)} のどれか(いまは 'nope')",
                "3 枚目: text に heading も points もない",
                "4 枚目: shot に image(digest/ からの相対パス)がない",
                "4 枚目: shot に url がない",
                "5 枚目: 画像 digest/none.png がない",
                "9 枚目: E",
                "10 枚目: 画像 digest/none.png がない",
                "12 枚目: html に html(digest/ からの相対パス)がない",
                "13 枚目: digest/none.html がない",
                "15 枚目: label、points の 2 個目 が文字列でない(「: 」を含むなら引用符で囲む)",
            ],
            ["7 枚目: image に source(出典)がない。記事の画像なら出典を書く", "9 枚目: W"],
        )
        actual = ([x.removeprefix(where) for x in errs], [x.removeprefix(where) for x in warns])
        assert expected == actual

    def test_reports_problems_of_clips_and_subtitles(self, target, meeting):
        # arrange
        subs = [
            "字幕",
            [9, 12, "外"],
            [15, 16, "中"],
            [11, 12, "長" * 31],
            [13, 14, "a\\Nb\\Nc"],
        ]
        clips = [{"end": 3}, {"start": 5, "end": 5}, {"start": 10, "end": 20, "subs": subs}]
        ep = meeting(EPISODE, [{"chapter": 1, "topics": [{"title": "録画", "clips": clips}]}])
        (ep.root / "rec.mp4").write_bytes(b"mp4")

        # act
        actual = target(ep, narration=False)

        # assert
        expected = (
            [
                "cuts.yaml: 1章「録画」: 'start'",
                "cuts.yaml: 1章「録画」の clip に start/end がない",
                "cuts.yaml: 1章「録画」の clip 5.0-5.0 は end が start 以下",
                "cuts.yaml: 1章「録画」の字幕 '字幕' は [開始, 終了, 文] の形でない",
                "cuts.yaml: 1章「録画」の字幕「外…」(9.0-12.0)が clip 10.0-20.0 の外",
            ],
            [
                "cuts.yaml: 1章「録画」の字幕「外…」の時刻が前の字幕より前",
                f"cuts.yaml: 1章「録画」の字幕「{'長' * 14}…」の時刻が前の字幕より前",
                f"cuts.yaml: 1章 字幕「{'長' * 14}…」の 1 行が 31 字(目安 28 字)",
                "cuts.yaml: 1章 字幕「a\\Nb\\Nc…」が 3 行以上",
            ],
        )
        assert expected == actual

    @pytest.fixture
    def recording(self, monkeypatch):
        """録画の大きさを 1280x720 とし、調べた回数を控える"""
        from digestlib import check

        sizes = []
        monkeypatch.setattr(check, "frame_size", lambda f: sizes.append(f.name) or (1280, 720))
        return sizes

    def test_reports_problems_of_follow(self, target, meeting, recording):
        # arrange
        clips = [
            {"start": 0, "end": 9, "follow": [[0, "山田"], [4, "鈴木"]]},
            {"start": 10, "end": 12, "follow": [[10, "山田"], [11, "all"]]},
        ]
        ep = meeting(
            EPISODE,
            [{"chapter": 1, "topics": [{"title": "対談", "clips": clips}]}],
            settings={"speakers": {"山田": "640:360:641:0"}},
        )
        (ep.root / "rec.mp4").write_bytes(b"mp4")

        # act
        actual = target(ep, narration=False)

        # assert
        expected = (
            [
                "digesta.md: speakers の 山田 は録画(1280x720)の中の 幅:高さ:左:上 で書く(いまは '640:360:641:0')",
                "cuts.yaml: 1章「対談」の follow の 鈴木 が digesta.md の speakers にない",
            ],
            [
                "cuts.yaml: 1章「対談」の clip 10.0-12.0 で画面が 1 回切り替わる(目安は 10 秒に 3 回まで)。落ち着かなければ減らす"
            ],
        )
        assert actual == expected

    @pytest.mark.parametrize(
        ("settings", "video", "expected"),
        [
            pytest.param({"speakers": {"山田": "640:360:0:0"}}, True, ["rec.mp4"], id="両方ある"),
            pytest.param({"speakers": {"山田": "640:360:0:0"}}, False, [], id="録画がない"),
            pytest.param({"speakers": None}, True, [], id="speakers が空"),
            pytest.param(None, True, [], id="speakers を書いていない"),
        ],
    )
    def test_probes_recording_only_for_speakers(
        self, target, meeting, recording, settings, video, expected
    ):
        # arrange
        ep = meeting(EPISODE, CUTS, NARRATION, settings)
        if video:
            (ep.root / "rec.mp4").write_bytes(b"mp4")

        # act
        errs, _ = target(ep)

        # assert
        assert (errs, recording) == ([], expected)

    def test_rejects_clips_in_full_layout(self, target, meeting):
        # arrange
        topics = [{"title": "録画", "clips": [{"start": 0, "end": 5}]}, *CUTS[0]["topics"]]
        ep = meeting(EPISODE, [{"chapter": 1, "topics": topics}], settings={"layout": "full"})
        (ep.root / "rec.mp4").write_bytes(b"mp4")

        # act
        actual = target(ep, narration=False)

        # assert
        expected = (
            [
                (
                    "cuts.yaml: 1章「録画」に clips がある。"
                    "layout: full は録画のない話題(slide / slides)だけ"
                )
            ],
            [],
        )
        assert expected == actual

    def test_reports_icons_in_wrong_shape(self, target, meeting):
        # arrange
        ep = meeting({**EPISODE, "icons": "star"}, CUTS, NARRATION)
        (ep.style_dir / "doodle.js").write_text("const ICONS = {};", encoding="utf-8")

        # act
        actual = target(ep)

        # assert
        assert actual == (["episode.yaml.icons はイラスト名のリストで指定する"], [])


class TestCmdPlan:
    @pytest.fixture
    def target(self):
        from digestlib.check import cmd_plan

        return cmd_plan

    def test_dies_when_texts_have_errors(self, target, meeting, capsys):
        # arrange
        ep = meeting()

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(minutes=None))

        # assert
        expected = (
            "エラー: 2 件の誤りを直してから video を実行する",
            "誤り: episode.yaml がない\n誤り: cuts.yaml がない\n",
        )
        assert expected == (str(e.value), capsys.readouterr().out)

    def test_estimates_length_of_compact_video(self, target, meeting, capsys):
        # arrange
        ep = meeting(
            {**EPISODE, "summary": {"recap": [{"text": "まとめ"}]}},
            CUTS,
            "## opening\nこんにちは\n## t1-1\n話です\n## summary\nまとめ\n",
            {"compact": True},
        )
        (ep.style_dir / "cards.html").write_text("EP.summary", encoding="utf-8")

        # act
        target(ep, SimpleNamespace(minutes=None))

        # assert
        rows = capsys.readouterr().out.splitlines()
        assert [x.split()[1] for x in rows[:3]] == ["opening", "t10", "summary"]

    def test_estimates_length_of_every_card_and_topic(self, target, meeting, capsys):
        # arrange
        episode = {
            "chapters": [
                {"title": "導入", "color": "teal", "recap": [{"text": "まとめ"}]},
                {"title": "結び", "color": "blue"},
            ],
            "ending": {"text": "終わり"},
            "outro": {"text": "次回"},
        }
        topics = [
            {"title": "録画", "clips": [{"start": 0, "end": 10}, {"start": 20, "end": 25}]},
            {
                "title": "束",
                "slides": [{"heading": "売上は伸びた"}, {"kind": "html", "html": "a.html"}],
            },
            *CUTS[0]["topics"],
        ]
        narration = (
            "## opening\nこんにちは\n## ch1\n章です\n## recap1\nまとめ\n## ch2\n章です\n"
            "## t1-2.1\n一枚目\n## t1-2.2\n二枚目\n## t1-3\n話です\n## ending\n終\n## outro\n次\n"
        )
        ep = meeting(episode, [{"chapter": 1, "topics": topics}], narration)
        (ep.root / "rec.mp4").write_bytes(b"mp4")
        (ep.digest / "a.html").write_text("<p>a</p>", encoding="utf-8")
        ep.out.mkdir()
        ep.image("1920").write_bytes(b"png")

        # act
        target(ep, SimpleNamespace(minutes=2))

        # assert
        assert capsys.readouterr().out == PLAN_ALL

    def test_skips_cards_turned_off_in_full_layout(self, target, meeting, capsys):
        # arrange
        episode = {
            "chapters": [{"title": "導入", "color": "teal", "recap": [{"text": "まとめ"}]}],
            "ending": {"text": "終わり"},
            "outro": {"text": "次回"},
        }
        ep = meeting(
            episode,
            CUTS,
            "## ending\n終\n",
            {"layout": "full", "full_cards": "ending"},
        )

        # act
        target(ep, SimpleNamespace(minutes=None))

        # assert
        assert capsys.readouterr().out == PLAN_FULL

    def test_estimates_length_without_slides(self, target, meeting, capsys):
        # arrange
        topics = [{"title": "録画", "clips": [{"start": 0, "end": 10}]}]
        ep = meeting(
            EPISODE, [{"chapter": 1, "topics": topics}], "## opening\nこんにちは\n## ch1\n章です\n"
        )
        (ep.root / "rec.mp4").write_bytes(b"mp4")

        # act
        target(ep, SimpleNamespace(minutes=0.265))

        # assert
        assert capsys.readouterr().out == PLAN_CLIPS

    def test_lists_switches_under_topic(self, target, meeting, monkeypatch, capsys):
        # arrange
        monkeypatch.setattr("digestlib.check.frame_size", lambda f: (1280, 720))
        clips = [
            {"start": 100, "end": 120, "follow": [[104.5, "山田"]]},
            {"start": 200, "end": 210, "follow": [[200, "山田"]]},
        ]
        ep = meeting(
            EPISODE,
            [{"chapter": 1, "topics": [{"title": "対談", "clips": clips}]}],
            "## opening\nこんにちは\n## ch1\n章です\n",
            {"speakers": {"山田": "640:360:0:0"}},
        )
        (ep.root / "rec.mp4").write_bytes(b"mp4")

        # act
        target(ep, SimpleNamespace(minutes=None))

        # assert
        assert capsys.readouterr().out.splitlines()[2:6] == PLAN_FOLLOW
