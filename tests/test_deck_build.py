import subprocess
import zipfile
from types import SimpleNamespace

import pytest
import yaml

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}


@pytest.fixture
def page():
    """白紙のスライドに部品を置く Page"""
    from digestlib.deck import Page
    from pptx import Presentation

    prs = Presentation()
    return Page(prs.slides.add_slide(prs.slide_layouts[6]), "テスト")


def texts(p):
    """スライドに置かれた文字を、置いた順に返す"""
    return [sh.text_frame.text for sh in p.s.shapes if sh.has_text_frame and sh.text_frame.text]


def names(p, head):
    """head で始まる名前の図形を、置いた順に返す"""
    return [sh.name for sh in p.s.shapes if sh.name.startswith(head)]


def connectors(p):
    """スライドに引かれた線の数"""
    from pptx.oxml.ns import qn

    return len(p.s.shapes._spTree.findall(qn("p:cxnSp")))


def theme_xml(prs):
    from lxml import etree
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    return etree.fromstring(prs.slide_master.part.part_related_by(RT.THEME).blob)


class TestDStack:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_stack

        return d_stack

    def test_draws_values_totals_and_legend(self, target, page):
        # arrange
        slide = {
            "unit": "件",
            "stack": {
                "series": ["A", "B", "C"],
                "hi": "B",
                "bars": [
                    {"label": "4月", "values": [10, 20, 0]},
                    {"label": "5月", "values": [30, None, 10], "plan": True, "detail": "見込み"},
                ],
            },
        }

        # act
        target(page, slide, 0, 0, 530, 366)

        # assert
        expected = {
            "parts": ["4月 A", "4月 B", "5月 A", "5月 C"],
            "texts": [
                *("10", "20", "30件", "4月"),
                *("30", "10", "40件", "5月", "見込み"),
                *("C", "B", "A"),  # 凡例は、最後の棒の積み順(上から)
            ],
        }
        actual = {"parts": names(page, ("4月", "5月")), "texts": texts(page)}
        assert expected == actual

    def test_draws_shares_with_bar_widths(self, target, page):
        # arrange
        slide = {
            "stack": {
                "series": ["A", "B"],
                "percent": True,
                "width_unit": "社",
                "bars": [
                    {"label": "X", "width": 3, "values": [1, 99]},
                    {"label": "Y", "width": 1, "values": [0, 0]},
                ],
            },
        }

        # act
        target(page, slide, 0, 0, 530, 366)

        # assert
        expected = {
            "parts": ["X A", "X B"],
            "texts": ["99%", "X", "3社", "Y", "1社", "A", "B"],
        }
        actual = {"parts": names(page, ("X ", "Y ")), "texts": texts(page)}
        assert expected == actual


class TestDCombo:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_combo

        return d_combo

    def test_draws_bars_and_line_with_gap(self, target, page):
        # arrange
        slide = {
            "unit": "万円",
            "combo": {
                "x": ["1月", "2月", "3月", "4月"],
                "plan_from": "4月",
                "hi": "3月",
                "bars": {"label": "売上", "values": [10, 20, 30, 40]},
                "line": {"label": "利益率", "unit": "%", "values": [5, None, 8, 9]},
            },
        }

        # act
        target(page, slide, 0, 0, 504, 326)

        # assert
        expected = {
            "parts": ["棒 1月", "棒 2月", "棒 3月", "棒 4月"],
            "texts": [
                *("10", "1月", "20", "2月", "30", "3月", "40", "4月"),
                *("5%", "8%", "9%"),
                *("利益率", "売上(万円)"),
            ],
            "connectors": 2,  # 3月→4月 の線と、横軸
        }
        actual = {"parts": names(page, "棒"), "texts": texts(page), "connectors": connectors(page)}
        assert expected == actual

    def test_draws_single_point_without_unit(self, target, page):
        # arrange
        slide = {
            "combo": {
                "x": ["a"],
                "bars": {"label": "棒", "values": [0]},
                "line": {"label": "線", "values": [3]},
            },
        }

        # act
        target(page, slide, 0, 0, 504, 326)

        # assert
        assert texts(page) == ["0", "a", "3", "線", "棒"]


class TestDTornado:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_tornado

        return d_tornado

    def test_draws_ranges_around_base(self, target, page):
        # arrange
        slide = {
            "unit": "万円",
            "tornado": {
                "base": {"label": "基準", "value": 100},
                "items": [
                    {"label": "価格", "low": 80, "high": 130, "hi": True, "detail": "1 割の上下"},
                    {"label": "数量", "low": 110, "high": 90},
                ],
            },
        }

        # act
        target(page, slide, 0, 0, 800, 300)

        # assert
        expected = {
            "parts": ["幅 価格", "幅 数量"],
            "texts": ["価格", "1 割の上下", "80", "130", "数量", "90", "110", "基準 100万円"],
            "connectors": 1,
        }
        actual = {"parts": names(page, "幅"), "texts": texts(page), "connectors": connectors(page)}
        assert expected == actual


class TestDLanes:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_lanes

        return d_lanes

    def test_draws_steps_across_lanes(self, target, page):
        # arrange
        slide = {
            "lanes": {
                "lanes": ["営業", "開発"],
                "steps": [
                    {"label": "受注", "lane": "営業"},
                    {"label": "確認", "lane": "営業", "hi": True},
                    {"label": "実装", "lane": "開発", "detail": "2 週間"},
                ],
            },
        }

        # act
        target(page, slide, 0, 0, 800, 300)

        # assert
        expected = {
            "parts": ["帯 営業"],
            "texts": ["営業", "開発", "受注", "確認", "実装", "2 週間"],
            "connectors": 2 + 1 + 3,  # 帯の境目、同じ帯の矢印、帯をまたぐ折れ線
        }
        actual = {"parts": names(page, "帯"), "texts": texts(page), "connectors": connectors(page)}
        assert expected == actual


class TestDBranch:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_branch

        return d_branch

    def test_draws_question_and_options(self, target, page):
        # arrange
        slide = {
            "branch": {
                "question": "予算はあるか",
                "options": [
                    {"when": "ある", "label": "外注する"},
                    {"when": "少し", "label": "半分作る", "hi": True, "detail": "残りは来期"},
                    {"when": "ない", "label": "見送る"},
                ],
            },
        }

        # act
        target(page, slide, 0, 0, 800, 300)

        # assert
        expected = {
            "texts": [
                "予算はあるか",
                *("ある", "外注する"),
                *("少し", "半分作る", "残りは来期"),
                *("ない", "見送る"),
            ],
            "connectors": 3 + 2 + 3,  # まん中の選択肢には縦の線がない
        }
        actual = {"texts": texts(page), "connectors": connectors(page)}
        assert expected == actual


class TestSetTheme:
    @pytest.fixture
    def target(self):
        from digestlib.deck import set_theme

        return set_theme

    def test_replaces_colors_fonts_and_effects(self, target):
        # arrange
        from pptx import Presentation

        prs = Presentation()

        # act
        target(prs, "#1d4fb0", "Meiryo")

        # assert
        root = theme_xml(prs)
        color = lambda k: [c.get("val") for c in root.find(f".//a:clrScheme/a:{k}", NS)]
        expected = {
            "accent1": ["1D4FB0"],
            "lt2": ["E8EDF7"],
            "dk1": ["1F2328"],
            "typefaces": {"Meiryo"},
            "fonts_by_language": 0,
            "effects": {"effectLst"},
        }
        actual = {
            "accent1": color("accent1"),
            "lt2": color("lt2"),
            "dk1": color("dk1"),
            "typefaces": {
                f.get("typeface")
                for k in ("latin", "ea")
                for f in root.findall(f".//a:fontScheme/*/a:{k}", NS)
            },
            "fonts_by_language": len(root.findall(".//a:fontScheme/*/a:font", NS)),
            "effects": {
                c.tag.split("}")[1] for x in root.findall(".//a:effectStyle", NS) for c in x
            },
        }
        assert expected == actual


class TestSetLayouts:
    @pytest.fixture
    def target(self):
        from digestlib.deck import set_layouts

        return set_layouts

    def test_keeps_cover_and_title_only_layouts(self, target):
        # arrange
        from pptx import Presentation
        from pptx.enum.text import MSO_ANCHOR
        from pptx.util import Pt

        prs = Presentation()

        # act
        cover, page = target(prs)

        # assert
        kinds = lambda lay: [sh.placeholder_format.type for sh in lay.placeholders]
        title = page.placeholders[0]
        expected = {
            "layouts": ["Title Slide", "Title Only"],
            "cover": [3, 4],  # 題名と副題
            "page": [1],  # 題名
            "master": [1, 2],  # 題名と本文
            "title_box": (Pt(44), Pt(38), Pt(872), Pt(62)),
            "anchors": (MSO_ANCHOR.BOTTOM, MSO_ANCHOR.TOP, MSO_ANCHOR.MIDDLE),
        }
        actual = {
            "layouts": [lay.name for lay in prs.slide_layouts],
            "cover": [int(k) for k in kinds(cover)],
            "page": [int(k) for k in kinds(page)],
            "master": [int(k) for k in kinds(prs.slide_master)],
            "title_box": (title.left, title.top, title.width, title.height),
            "anchors": (
                cover.placeholders[0].text_frame.vertical_anchor,
                cover.placeholders[1].text_frame.vertical_anchor,
                title.text_frame.vertical_anchor,
            ),
        }
        assert expected == actual

    def test_leaves_extra_placeholder_of_template_as_is(self, target):
        # arrange
        from pptx import Presentation

        prs = Presentation()
        extra = next(sh for sh in prs.slide_master.placeholders if sh.placeholder_format.type == 15)
        extra._element.ph.set("type", "body")  # フッターを、消されない 3 つ目の枠に変える
        before = (extra.left, extra.top, extra.width, extra.height)

        # act
        target(prs)

        # assert
        kept = prs.slide_master.placeholders[2]
        assert before == (kept.left, kept.top, kept.width, kept.height)


class TestPageNumber:
    @pytest.fixture
    def target(self):
        from digestlib.deck import page_number

        return page_number

    def test_puts_slide_number_field(self, target, page):
        # act
        target(page)

        # assert
        sh = next(sh for sh in page.s.shapes if sh.name == "ページ番号")
        fields = sh._element.findall(".//a:fld", NS)
        expected = [("slidenum", "0")]
        actual = [(f.get("type"), f.findtext("a:t", namespaces=NS)) for f in fields]
        assert expected == actual


class TestCheckDeck:
    @pytest.fixture
    def target(self):
        from digestlib.deck import check_deck

        return check_deck

    @pytest.mark.parametrize(
        "deck",
        [
            ["題名"],
            {"title": " ", "slides": [{"heading": "見出し"}]},
            {"title": "題名", "slides": "なし"},
            {"title": "題名", "slides": []},
        ],
    )
    def test_requires_title_and_slides(self, target, deck):
        # act
        actual = target(deck)

        # assert
        assert actual == (
            ["deck.yaml に title(資料の題名)と slides(スライドのリスト)を書く"],
            [],
        )

    def test_accepts_deck_starting_with_summary(self, target):
        # arrange
        deck = {
            "title": "報告",
            "accent": "#1d4fb0",
            "slides": [
                {
                    "kind": "summary",
                    "heading": "開封率は上がった",
                    "points": [{"label": "結果", "text": "57% になった"}],
                },
                {"heading": "件名を短くした", "points": ["20 字にした"]},
                {
                    "kind": "actions",
                    "heading": "次は本文を直す",
                    "decisions": ["本文を短くする"],
                    "todos": [{"what": "案を書く"}],
                },
                {
                    "kind": "cycle",
                    "heading": "改善は毎月まわす",
                    "points": ["月初に測る"],
                    "cycle": [{"label": "測る"}, {"label": "直す"}, {"label": "配る"}],
                },
            ],
        }

        # act
        actual = target(deck)

        # assert
        assert actual == ([], [])

    def test_lists_errors_of_each_slide(self, target):
        # arrange
        deck = {
            "title": "報告",
            "accent": "blue",
            "slides": [
                "文だけ",
                {"kind": "marks", "heading": "写真で見る"},
                {"kind": "text"},
                {"kind": "summary", "heading": "要旨を書いた", "points": ["文だけ"]},
                {"kind": "cycle", "heading": "改善はまわす", "points": "文"},
                {"kind": "actions", "heading": "次を決めた", "todos": "書く", "open": [""]},
                {"kind": "actions", "heading": "次を決めた"},
            ],
        }

        # act
        errs, warns = target(deck)

        # assert
        from digestlib.deck import DECK_KINDS

        kinds = " / ".join(DECK_KINDS)
        expected = (
            [
                'accent は "#1d4fb0" の形で書く(引用符で囲む)',
                f"deck.yaml: 1 枚目 の kind は {kinds} のどれか(いまは None)",
                f"deck.yaml: 2 枚目 の kind は {kinds} のどれか(いまは 'marks')",
                "deck.yaml: 3 枚目 に heading がない",
                "deck.yaml: 3 枚目 に points がない",
                "deck.yaml: 4 枚目 の points は label(論点)と text(答え)のリスト",
                "deck.yaml: 5 枚目 の points は文のリスト(「: 」を含むなら引用符で囲む)",
                "deck.yaml: 5 枚目: cycle に cycle(リスト)がない",
                "deck.yaml: 6 枚目 の todos は what(やること)・who・due のリスト",
                "deck.yaml: 6 枚目 の open は文のリスト(「: 」を含むなら引用符で囲む)",
                "deck.yaml: 7 枚目 に decisions / open / todos のどれもない",
            ],
            [],
        )
        assert expected == (errs, warns)

    def test_warns_when_first_slide_is_not_summary(self, target):
        # arrange
        deck = {
            "title": "報告",
            "slides": [
                {
                    "kind": "cycle",
                    "heading": "改善は毎月まわす",
                    "cycle": [{"label": "測る"}, {"label": "直す"}],
                },
            ],
        }

        # act
        actual = target(deck)

        # assert
        assert actual == (
            [],
            [
                "deck.yaml: 1 枚目: cycle が 2 個(目安 3〜6 個)",
                "deck.yaml: 1 枚目が summary(要旨)でない(最初に答えを書く)",
            ],
        )


DECK = {
    "title": "開封率の<mark>報告</mark>",
    "subtitle": "4 月の配信",
    "author": "配信係",
    "slides": [
        {
            "kind": "summary",
            "heading": "開封率は上がった",
            "points": [{"label": "結果", "text": "57% になった"}],
        },
        {
            "kind": "cycle",
            "heading": "改善は毎月まわす",
            "label": "進め方",
            "so": "来月も続ける",
            "note": "4 月の会議より",
            "points": ["月初に測る"],
            "cycle": [{"label": "測る"}, {"label": "直す"}, {"label": "配る"}],
        },
    ],
}


class TestCmdDeck:
    @pytest.fixture
    def target(self):
        from digestlib.deck import cmd_deck

        return cmd_deck

    @pytest.fixture
    def ep(self, tmp_path):
        """digest/ のある会議のフォルダ。write(deck) で deck.yaml を書く"""
        digest = tmp_path / "digest"
        digest.mkdir()
        out = tmp_path / "output"
        return SimpleNamespace(
            digest=digest,
            out=out,
            style={"accent": "#aa0000"},
            need_digest=lambda: None,
            doc=lambda kind, ext: out / f"mtg_{kind}.{ext}",
            write=lambda d: (digest / "deck.yaml").write_text(
                d if isinstance(d, str) else yaml.safe_dump(d, allow_unicode=True),
                encoding="utf-8",
            ),
        )

    @pytest.fixture
    def soffice(self, monkeypatch):
        """LibreOffice の代わり。made=True なら PDF を書く。呼ばれたコマンドと、渡された pptx のテーマを覚える"""

        def fake(made=True, path="/opt/soffice"):
            from digestlib import deck

            seen = SimpleNamespace(cmds=[], themes=[])

            def run(cmd, **kw):
                src, outdir = cmd[-1], cmd[cmd.index("--outdir") + 1]
                seen.cmds.append(cmd)
                with zipfile.ZipFile(src) as z:
                    seen.themes.append(z.read("ppt/theme/theme1.xml").decode("utf-8"))
                if made:
                    (deck.Path(outdir) / (deck.Path(src).stem + ".pdf")).write_bytes(b"%PDF")
                return subprocess.CompletedProcess(cmd, 0 if made else 1, "", "変換できない")

            monkeypatch.setattr(
                deck.shutil, "which", lambda name: path if name == "soffice" else None
            )
            monkeypatch.setattr(deck.subprocess, "run", run)
            return seen

        return fake

    def test_dies_without_deck_yaml(self, target, ep):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep, None)

        # assert
        assert "digest/deck.yaml がない" in str(e.value)

    def test_dies_when_yaml_is_broken(self, target, ep):
        # arrange
        ep.write("title: [")

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, None)

        # assert
        assert "deck.yaml が YAML として読めない" in str(e.value)

    def test_dies_after_printing_errors_and_warnings(self, target, ep, capsys):
        # arrange
        ep.write(
            {
                "title": "報告",
                "slides": [
                    {"kind": "cycle", "cycle": [{"label": "測る"}, {"label": "直す"}]},
                ],
            }
        )

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, None)

        # assert
        expected = [
            "注意: deck.yaml: 1 枚目: cycle が 2 個(目安 3〜6 個)",
            "誤り: deck.yaml: 1 枚目 に heading がない",
            "エラー: 1 件の誤りを直してから deck を実行する",
        ]
        actual = [*capsys.readouterr().out.splitlines(), str(e.value)]
        assert expected == actual

    def test_writes_pptx_without_pdf_when_libreoffice_is_missing(self, target, ep, soffice, capsys):
        # arrange
        from pptx import Presentation

        soffice(path=None)
        ep.write(DECK)
        ep.out.mkdir()
        (ep.out / "mtg_deck.pdf").write_bytes(b"old")

        # act
        target(ep, None)

        # assert
        prs = Presentation(ep.out / "mtg_deck.pptx")
        out = capsys.readouterr().out.splitlines()
        expected = {
            "files": ["mtg_deck.pptx"],
            "title": "開封率の報告",
            "author": "配信係",
            "accent": "AA0000",
            "cover": ["開封率の報告", "4 月の配信\n配信係"],
            "second": [
                *("改善は毎月まわす", "進め方", "来月も続ける", "月初に測る"),
                *("測る", "直す", "配る"),
                *("4 月の会議より", "0"),
            ],
            "out": [
                "見出しの列(続けて読んで、話が飛ばないか確かめる):",
                "  1   開封率は上がった",
                "  2   改善は毎月まわす",
                f"出力: {ep.out / 'mtg_deck.pptx'}(表紙を含めて 3 枚)",
                (
                    "PDF は作っていない(LibreOffice がない)。PowerPoint の「PDF として保存」か、"
                    "LibreOffice を入れて(brew install --cask libreoffice)もう一度実行する"
                ),
            ],
        }
        actual = {
            "files": sorted(f.name for f in ep.out.iterdir()),
            "title": prs.core_properties.title,
            "author": prs.core_properties.author,
            "accent": theme_xml(prs).find(".//a:clrScheme/a:accent1/a:srgbClr", NS).get("val"),
            "cover": texts(SimpleNamespace(s=prs.slides[0])),
            "second": texts(SimpleNamespace(s=prs.slides[2])),
            "out": out,
        }
        assert expected == actual

    def test_converts_to_pdf_with_font_of_macos(self, target, ep, soffice, monkeypatch, capsys):
        # arrange
        from digestlib import deck
        from pptx import Presentation

        monkeypatch.setattr(deck.sys, "platform", "darwin")
        seen = soffice()
        ep.write(
            {
                "title": "報告",
                "accent": "#00aa00",
                "slides": [{"heading": "件名を短くした", "points": ["20 字にした"] * 30}],
            }
        )

        # act
        target(ep, None)

        # assert
        with zipfile.ZipFile(ep.out / "mtg_deck.pptx") as z:
            saved = z.read("ppt/theme/theme1.xml").decode("utf-8")
        cmd = seen.cmds[0]
        out = capsys.readouterr().out.splitlines()
        expected = {
            "cmd": [
                "/opt/soffice",
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(ep.out),
                "mtg_deck.pptx",
            ],
            "fonts": (True, False, True),
            "placeholders": 1,  # 副題がないので、表紙には題名だけが残る
            "out": [
                "注意: deck.yaml: 1 枚目が summary(要旨)でない(最初に答えを書く)",
                "警告: 1 枚目(text): 箇条が枠に入りきらない(30 個。減らすか、2 枚に分ける)",
                f"出力: {ep.out / 'mtg_deck.pdf'}",
            ],
        }
        actual = {
            "cmd": [cmd[0], *cmd[2:-1], deck.Path(cmd[-1]).name],
            "fonts": (
                "Hiragino Kaku Gothic ProN" in seen.themes[0],
                "Hiragino Kaku Gothic ProN" in saved,
                "Meiryo" in saved,
            ),
            "placeholders": len(Presentation(ep.out / "mtg_deck.pptx").slides[0].placeholders),
            "out": [out[0], out[1], out[-1]],
        }
        assert expected == actual

    def test_dies_when_pdf_is_not_made(self, target, ep, soffice):
        # arrange
        seen = soffice(made=False)
        ep.write({**DECK, "font": "Yu Gothic"})

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, None)

        # assert
        expected = {
            "font": True,
            "pptx": True,
            "err": "エラー: PDF の変換に失敗した(pptx はできている)\n変換できない",
        }
        actual = {
            "font": "Yu Gothic" in seen.themes[0],
            "pptx": (ep.out / "mtg_deck.pptx").exists(),
            "err": str(e.value),
        }
        assert expected == actual
