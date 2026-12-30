import pytest

AREA = (44, 100, 872, 380)  # 図解を描く範囲(x, y, w, h)


@pytest.fixture
def page():
    """白紙のスライドに部品を置く Page"""
    from digestlib.deck import Page
    from pptx import Presentation

    prs = Presentation()
    return Page(prs.slides.add_slide(prs.slide_layouts[6]), "p1")


def texts(page):
    """文字のある図形の文字を、置いた順に返す"""
    return [sh.text_frame.text for sh in page.s.shapes if sh.has_text_frame and sh.text_frame.text]


def lines(page):
    """線(コネクタ)を、置いた順に返す"""
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    return [sh for sh in page.s.shapes if sh.shape_type == MSO_SHAPE_TYPE.LINE]


def table(page):
    """スライドにある表"""
    return next(sh.table for sh in page.s.shapes if sh.has_table)


def cells(page):
    """表の文字を行ごとに返す"""
    return [[c.text for c in row.cells] for row in table(page).rows]


def named(page, prefix):
    """名前が prefix で始まる図形"""
    return [sh for sh in page.s.shapes if sh.name.startswith(prefix)]


class TestDeckKinds:
    @pytest.fixture
    def target(self):
        from digestlib.deck import DECK_KINDS

        return DECK_KINDS

    def test_excludes_marks(self, target):
        # act
        actual = (target[:3], "marks" in target, "bars" in target)

        # assert
        assert actual == (("text", "summary", "actions"), False, True)


class TestNum:
    @pytest.fixture
    def target(self):
        from digestlib.deck import num

        return num

    @pytest.mark.parametrize(
        ("value", "expected"),
        [("1,200円", 1200.0), ("-3.5%", -3.5), (42, 42.0), ("なし", 0.0)],
    )
    def test_takes_number_out_of_text(self, target, value, expected):
        # act
        actual = target(value)

        # assert
        assert actual == expected


class TestFmt:
    @pytest.fixture
    def target(self):
        from digestlib.deck import fmt

        return fmt

    @pytest.mark.parametrize(
        ("args", "expected"),
        [
            ((1234.5, "件"), "1,234.5件"),
            ((-2, None), "−2"),
            ((3, "", True), "+3"),
            ((-3, "%", True), "−3%"),
            ((0, "", True), "±0"),
        ],
    )
    def test_formats_number_with_sign_and_unit(self, target, args, expected):
        # act
        actual = target(*args)

        # assert
        assert actual == expected


class TestTicks:
    @pytest.fixture
    def target(self):
        from digestlib.deck import ticks

        return ticks

    @pytest.mark.parametrize(
        ("lo", "hi", "expected"),
        [(0, 100, [0, 25, 50, 75, 100]), (0, 3, [0, 1, 2, 3]), (5, 5, [5])],
    )
    def test_divides_range_by_round_step(self, target, lo, hi, expected):
        # act
        actual = target(lo, hi)

        # assert
        assert actual == expected


class TestRuns:
    @pytest.fixture
    def target(self):
        from digestlib.deck import runs

        return runs

    def test_splits_by_mark_and_drops_other_tags(self, target):
        # act
        actual = target("<mark>強</mark>調<br/>次<b>太</b>")

        # assert
        assert actual == [("強", True), ("調\n次太", False)]


class TestEm:
    @pytest.fixture
    def target(self):
        from digestlib.deck import em

        return em

    def test_counts_halfwidth_narrower(self, target):
        # act
        actual = target("あa")

        # assert
        assert actual == pytest.approx(1.58)


class TestTextLines:
    @pytest.fixture
    def target(self):
        from digestlib.deck import text_lines

        return text_lines

    def test_counts_wrapped_lines_of_each_paragraph(self, target):
        # act
        actual = target("ああああ<br>あ", 30, 10)

        # assert
        assert actual == 3


class TestPageColor:
    @pytest.fixture
    def target(self, page):
        return page.color

    def test_sets_theme_color(self, target, page):
        # arrange
        from pptx.enum.dml import MSO_THEME_COLOR

        run = page.s.shapes.add_textbox(0, 0, 100, 100).text_frame.paragraphs[0].add_run()

        # act
        target(run.font.color, "tint")

        # assert
        assert run.font.color.theme_color == MSO_THEME_COLOR.BACKGROUND_2


class TestPageWrite:
    @pytest.fixture
    def frame(self, page):
        return page.s.shapes.add_textbox(0, 0, 100, 100).text_frame

    @pytest.fixture
    def target(self, page):
        return page.write

    def test_shrinks_text_until_it_fits(self, target, page, frame):
        # arrange
        from pptx.util import Pt

        # act
        target(frame, "あああああ", 100, 20, 20)

        # assert
        assert (frame.paragraphs[0].runs[0].font.size, page.warns) == (Pt(16), [])

    def test_warns_when_text_does_not_fit_at_lower_limit(self, target, page, frame):
        # arrange
        from pptx.util import Pt

        # act
        target(frame, "あ" * 20, 100, 30, 20)

        # assert
        assert (frame.paragraphs[0].runs[0].font.size, page.warns) == (
            Pt(10.5),
            [f"「{'あ' * 14}」が枠に入りきらない(文を短くするか、2 枚に分ける)"],
        )

    def test_writes_paragraphs_with_marked_runs(self, target, frame):
        # arrange
        from pptx.enum.dml import MSO_THEME_COLOR
        from pptx.enum.text import PP_ALIGN

        # act
        target(frame, "一<mark>二</mark><br>三", 100, 100, 12, align="right")

        # assert
        actual = [
            (p.alignment, [(r.text, r.font.bold, r.font.color.theme_color) for r in p.runs])
            for p in frame.paragraphs
        ]
        assert actual == [
            (
                PP_ALIGN.RIGHT,
                [("一", False, MSO_THEME_COLOR.TEXT_1), ("二", True, MSO_THEME_COLOR.ACCENT_1)],
            ),
            (PP_ALIGN.RIGHT, [("三", False, MSO_THEME_COLOR.TEXT_1)]),
        ]


class TestPageBox:
    @pytest.fixture
    def target(self, page):
        return page.box

    def test_puts_textbox_with_text(self, target):
        # arrange
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        from pptx.enum.text import MSO_ANCHOR
        from pptx.util import Pt

        # act
        actual = target(10, 20, 200, 40, "見出し", anchor="top", pad=4)

        # assert
        assert (
            actual.shape_type,
            actual.left,
            actual.text_frame.text,
            actual.text_frame.vertical_anchor,
            actual.text_frame.margin_left,
        ) == (MSO_SHAPE_TYPE.TEXT_BOX, Pt(10), "見出し", MSO_ANCHOR.TOP, Pt(4))

    def test_puts_filled_shape_without_outline(self, target):
        # arrange
        from pptx.enum.dml import MSO_FILL, MSO_THEME_COLOR

        # act
        actual = target(0, 0, 50, 50, fill="acc", shape="OVAL", rot=90, name="丸")

        # assert
        assert (
            actual.fill.fore_color.theme_color,
            actual.line.fill.type,
            actual.rotation,
            actual.name,
        ) == (MSO_THEME_COLOR.ACCENT_1, MSO_FILL.BACKGROUND, 90.0, "丸")

    @pytest.mark.parametrize("dash", [True, False])
    def test_puts_outlined_shape_without_fill(self, target, dash):
        # arrange
        from pptx.enum.dml import MSO_FILL, MSO_LINE, MSO_THEME_COLOR
        from pptx.util import Pt

        # act
        actual = target(0, 0, 50, 50, line="dark", lw=2, dash=dash)

        # assert
        assert (
            actual.fill.type,
            actual.line.color.theme_color,
            actual.line.width,
            actual.line.dash_style,
        ) == (MSO_FILL.BACKGROUND, MSO_THEME_COLOR.ACCENT_3, Pt(2), MSO_LINE.DASH if dash else None)


class TestPageLine:
    @pytest.fixture
    def target(self, page):
        return page.line

    def test_puts_solid_line(self, target):
        # arrange
        from pptx.enum.dml import MSO_THEME_COLOR
        from pptx.oxml.ns import qn
        from pptx.util import Pt

        # act
        actual = target(10, 20, 110, 20, "ln", 1)

        # assert
        assert (
            actual.begin_x,
            actual.end_x,
            actual.line.color.theme_color,
            actual.line.width,
            actual.line.dash_style,
            actual.line._ln.find(qn("a:tailEnd")),
        ) == (Pt(10), Pt(110), MSO_THEME_COLOR.ACCENT_4, Pt(1), None, None)

    def test_puts_dashed_arrow(self, target):
        # arrange
        from pptx.enum.dml import MSO_LINE
        from pptx.oxml.ns import qn

        # act
        actual = target(0, 0, 100, 0, dash=True, arrow=True)

        # assert
        assert (actual.line.dash_style, actual.line._ln.find(qn("a:tailEnd")).get("type")) == (
            MSO_LINE.DASH,
            "triangle",
        )


class TestPagePair:
    @pytest.fixture
    def target(self, page):
        return page.pair

    def test_puts_label_alone_without_detail(self, target, page):
        # act
        actual = target(0, 0, 200, 80, "名前", None, fill="paper", line="ln")

        # assert
        assert (actual.text_frame.text, len(page.s.shapes)) == ("名前", 1)

    def test_puts_label_over_detail_in_one_frame(self, target, page):
        # arrange
        from pptx.enum.dml import MSO_THEME_COLOR

        # act
        target(0, 0, 200, 80, "名前", "補足", fill="paper", line="ln", pad=10)

        # assert
        frame, label, detail = page.s.shapes
        assert (
            frame.has_text_frame and frame.text_frame.text,
            label.text_frame.text,
            detail.text_frame.text,
            detail.text_frame.paragraphs[0].runs[0].font.color.theme_color,
            label.top + label.height == detail.top,
        ) == ("", "名前", "補足", MSO_THEME_COLOR.TEXT_2, True)


class TestPageTable:
    @pytest.fixture
    def target(self, page):
        return page.table

    def test_puts_table_with_thick_rule_under_head(self, target, page):
        # arrange
        from pptx.oxml.ns import qn
        from pptx.util import Pt

        rows = [
            {"head": True, "cells": [("項目", "left", True, "sub"), ("値", "right", True, "sub")]},
            {"cells": [("A", "left", False, "ink"), ("1", "right", False, "ink")]},
            {"cells": [("B", "left", False, "ink"), (None, "right", False, "ink")]},
        ]

        # act
        target(0, 0, 300, 200, [2, 1], rows, "表")

        # assert
        t = table(page)

        def rule(r, side):
            ln = t.cell(r, 0)._tc.tcPr.find(qn(f"a:{side}"))
            return int(ln.get("w")), [c.get("val") for c in ln.iter(qn("a:schemeClr"))]

        assert {
            "name": page.s.shapes[0].name,
            "cells": cells(page),
            "heights": [r.height for r in t.rows],
            "widths": [c.width for c in t.columns],
            "head_top": rule(0, "lnT"),
            "head_bottom": rule(0, "lnB"),
            "body_top": rule(1, "lnT"),
            "body_bottom": rule(1, "lnB"),
            "body_left": rule(1, "lnL"),
        } == {
            "name": "表",
            "cells": [["項目", "値"], ["A", "1"], ["B", ""]],
            "heights": [Pt(26), Pt(58), Pt(58)],
            "widths": [Pt(200), Pt(100)],
            "head_top": (Pt(1.75), []),
            "head_bottom": (Pt(1.75), ["tx1"]),
            "body_top": (Pt(1.75), ["tx1"]),
            "body_bottom": (Pt(0.75), ["accent4"]),
            "body_left": (Pt(0.75), []),
        }

    def test_fills_rows_and_heat_cells(self, target, page):
        # arrange
        from pptx.enum.dml import MSO_THEME_COLOR
        from pptx.util import Pt

        rows = [
            {
                "fill": "tint",
                "cells": [("A", "left", True, "acc"), ("◎", "center", True, "acc")],
            },
            {
                "heat": {1: 0.5},
                "cells": [("B", "left", False, "ink"), ("5", "right", False, "ink")],
            },
        ]

        # act
        target(0, 0, 300, 60, [1, 1], rows, "表")

        # assert
        t = table(page)
        assert (
            [r.height for r in t.rows],
            t.cell(0, 0).fill.fore_color.theme_color,
            t.cell(0, 1).text_frame.paragraphs[0].runs[0].font.size,
            t.cell(1, 0).fill.type,
            t.cell(1, 1).fill.fore_color.theme_color,
            t.cell(1, 1).fill.fore_color.brightness,
        ) == (
            [Pt(30), Pt(30)],
            MSO_THEME_COLOR.BACKGROUND_2,
            Pt(20),
            None,
            MSO_THEME_COLOR.ACCENT_1,
            0.76,
        )


class TestPageBullets:
    @pytest.fixture
    def target(self, page):
        return page.bullets

    def test_puts_items_in_one_textbox(self, target, page):
        # arrange
        from pptx.oxml.ns import qn
        from pptx.util import Pt

        # act
        target(0, 0, 400, 200, ["一つめ", "<mark>大事</mark>な点"], 16)

        # assert
        paras = page.s.shapes[0].text_frame.paragraphs
        assert (
            [[(r.text, r.font.bold, r.font.size) for r in p.runs] for p in paras],
            [p._p.pPr.find(qn("a:buChar")).get("char") for p in paras],
            len(page.s.shapes),
            page.warns,
        ) == (
            [
                [("一つめ", False, Pt(16))],
                [("大事", True, Pt(16)), ("な点", False, Pt(16))],
            ],
            ["•", "•"],
            1,
            [],
        )

    def test_warns_when_items_do_not_fit_at_lower_limit(self, target, page):
        # arrange
        from pptx.util import Pt

        # act
        target(0, 0, 400, 30, ["一", "二", "三"], 16)

        # assert
        run = page.s.shapes[0].text_frame.paragraphs[0].runs[0]
        assert (run.font.size, page.warns) == (
            Pt(10.5),
            ["箇条が枠に入りきらない(3 個。減らすか、2 枚に分ける)"],
        )


class TestDText:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_text

        return d_text

    @pytest.mark.parametrize(
        ("slide", "expected"), [({"points": ["一", "二"]}, ["一\n二"]), ({}, [])]
    )
    def test_puts_points_as_bullets(self, target, page, slide, expected):
        # act
        target(page, slide, *AREA)

        # assert
        assert (texts(page), len(page.s.shapes)) == (expected, 1)


class TestDSummary:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_summary

        return d_summary

    def test_puts_label_and_text_between_rules(self, target, page):
        # arrange
        slide = {"points": [{"label": "結論", "text": "進める"}, {"label": "理由", "text": "安い"}]}

        # act
        target(page, slide, *AREA)

        # assert
        assert (texts(page), len(lines(page))) == (["結論", "進める", "理由", "安い"], 3)


class TestDActions:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_actions

        return d_actions

    def test_puts_lists_side_by_side_without_todos(self, target, page):
        # arrange
        slide = {"decisions": ["採用する"], "open": ["時期", "予算"]}

        # act
        target(page, slide, *AREA)

        # assert
        assert (texts(page), [sh.has_table for sh in page.s.shapes].count(True)) == (
            ["決まったこと", "採用する", "決まっていないこと", "時期\n予算"],
            0,
        )

    def test_puts_todo_table_alone(self, target, page):
        # arrange
        slide = {"todos": [{"what": "見積もる", "who": "山田", "due": "3/1"}, {"what": "調べる"}]}

        # act
        target(page, slide, *AREA)

        # assert
        assert (texts(page), cells(page)) == (
            [],
            [["やること", "担当", "期限"], ["見積もる", "山田", "3/1"], ["調べる", "未定", "未定"]],
        )

    def test_puts_todo_table_under_lists(self, target, page):
        # arrange
        from pptx.util import Pt

        slide = {"decisions": ["採用する"], "todos": [{"what": "見積もる"}]}

        # act
        target(page, slide, *AREA)

        # assert
        top = next(sh.top for sh in page.s.shapes if sh.has_table)
        assert (texts(page), top) == (["決まったこと", "採用する"], Pt(100 + 380 * 0.42 + 10))


class TestDTable:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_table

        return d_table

    def test_aligns_columns_by_content_and_adds_conclusion(self, target, page):
        # arrange
        from pptx.enum.dml import MSO_THEME_COLOR
        from pptx.enum.text import PP_ALIGN

        slide = {
            "table": {
                "corner": "案",
                "so": "結論",
                "columns": ["評価", "価格", "備考"],
                "rows": [
                    {"label": "A", "cells": ["◎", "100", None], "hi": True, "so": "採用"},
                    {"label": "B", "cells": ["×", "1,200", "導入に時間がかかる"], "base": True},
                ],
            }
        }

        # act
        target(page, slide, *AREA)

        # assert
        t = table(page)
        assert (
            cells(page),
            [c.text_frame.paragraphs[0].alignment for c in t.rows[1].cells],
            t.cell(1, 0).fill.fore_color.theme_color,
            t.cell(2, 0).text_frame.paragraphs[0].runs[0].font.color.theme_color,
        ) == (
            [
                ["案", "評価", "価格", "備考", "結論"],
                ["A", "◎", "100", "", "採用"],
                ["B", "×", "1,200", "導入に時間がかかる", ""],
            ],
            [PP_ALIGN.LEFT, PP_ALIGN.CENTER, PP_ALIGN.RIGHT, PP_ALIGN.LEFT, PP_ALIGN.LEFT],
            MSO_THEME_COLOR.BACKGROUND_2,
            MSO_THEME_COLOR.TEXT_2,
        )

    def test_fills_number_cells_by_value(self, target, page):
        # arrange
        slide = {
            "table": {
                "heat": True,
                "columns": ["1月", "2月"],
                "rows": [
                    {"label": "A", "cells": ["10", "20"]},
                    {"label": "B", "cells": ["30", "-"]},
                ],
            }
        }

        # act
        target(page, slide, *AREA)

        # assert
        t = table(page)

        def shade(r, c):
            return t.cell(r, c).fill.type and t.cell(r, c).fill.fore_color.brightness

        assert (cells(page)[0], [shade(r, c) for r in (1, 2) for c in (1, 2)]) == (
            ["", "1月", "2月"],
            [1.0, 0.76, 0.52, None],
        )


class TestDBars:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_bars

        return d_bars

    def test_puts_bars_in_proportion_to_value(self, target, page):
        # arrange
        from pptx.util import Pt

        slide = {
            "unit": "件",
            "bars": [
                {"label": "A", "value": 10, "hi": True},
                {"label": "B", "value": "5", "text": "五"},
            ],
        }

        # act
        target(page, slide, *AREA)

        # assert
        assert (texts(page), [sh.width for sh in named(page, "棒 ")], len(lines(page))) == (
            ["A", "10件", "B", "五"],
            [Pt(634), Pt(317)],
            0,
        )

    def test_puts_target_line_and_difference(self, target, page):
        # arrange
        from pptx.enum.dml import MSO_FILL, MSO_LINE

        slide = {
            "unit": "件",
            "target": {"label": "目標", "value": 80},
            "diff": {"from": "今", "to": "次"},
            "bars": [
                {"label": "今", "value": 40},
                {"label": "次", "value": 60, "plan": True, "hi": True},
                {"label": "先", "value": 70, "plan": True},
            ],
        }

        # act
        target(page, slide, *AREA)

        # assert
        bars = named(page, "棒 ")
        assert (
            texts(page),
            len(lines(page)),
            [b.line.fill.type == MSO_FILL.BACKGROUND or b.line.dash_style for b in bars],
        ) == (
            ["目標 80件", "今", "40件", "次", "60件", "先", "70件", "+20件"],
            4,
            [True, MSO_LINE.DASH, MSO_LINE.DASH],
        )


class TestDShare:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_share

        return d_share

    def test_puts_segments_with_percentages(self, target, page):
        # arrange
        from pptx.util import Pt

        slide = {
            "share": [
                {"label": "A", "value": 3, "hi": True},
                {"label": "B", "value": 1, "text": "残り"},
            ]
        }

        # act
        target(page, slide, *AREA)

        # assert
        assert (texts(page), [sh.width for sh in named(page, "区切り ")]) == (
            ["A", "75%", "B", "残り"],
            [Pt(869 * 0.75), Pt(869 * 0.25)],
        )


class TestStat:
    @pytest.fixture
    def target(self):
        from digestlib.deck import stat

        return stat

    @pytest.mark.parametrize(
        ("q", "expected"),
        [
            ({"value": "98%", "label": "満足", "note": "n=50"}, ["98%", "満足", "n=50"]),
            ({"value": "3", "label": "件"}, ["3", "件"]),
        ],
    )
    def test_puts_value_label_and_note(self, target, page, q, expected):
        # act
        target(page, 0, 0, 200, 150, q)

        # assert
        assert texts(page) == expected


class TestDStats:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_stats

        return d_stats

    def test_centers_stats_in_a_row(self, target, page):
        # arrange
        from pptx.util import Pt

        slide = {"stats": [{"value": "1", "label": "一"}, {"value": "2", "label": "二"}]}

        # act
        target(page, slide, *AREA)

        # assert
        frames = [sh for sh in page.s.shapes if not sh.text_frame.text]
        assert (texts(page), [(sh.left, sh.top, sh.width, sh.height) for sh in frames]) == (
            ["1", "一", "2", "二"],
            [
                (Pt(44 + 154), Pt(100 + 95), Pt(270), Pt(190)),
                (Pt(44 + 154 + 294), Pt(100 + 95), Pt(270), Pt(190)),
            ],
        )


class TestDVoices:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_voices

        return d_voices

    def test_puts_stats_beside_quotes(self, target, page):
        # arrange
        from pptx.enum.dml import MSO_THEME_COLOR
        from pptx.util import Pt

        slide = {
            "voices": {
                "stats": [{"value": "8割", "label": "賛成"}],
                "quotes": [{"text": "高い", "who": "営業", "tone": "bad"}, {"text": "速い"}],
            }
        }

        # act
        target(page, slide, *AREA)

        # assert
        bands = [sh for sh in page.s.shapes if sh.width == Pt(6)]
        assert (texts(page), [sh.fill.fore_color.theme_color for sh in bands]) == (
            ["8割", "賛成", "「高い」", "営業", "「速い」"],
            [MSO_THEME_COLOR.ACCENT_3, MSO_THEME_COLOR.ACCENT_1],
        )


class TestDCards:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_cards

        return d_cards

    def test_puts_cards_with_accent_band(self, target, page):
        # arrange
        from pptx.util import Pt

        slide = {"cards": [{"heading": "速さ", "text": "2 倍"}, {"heading": "安さ"}]}

        # act
        target(page, slide, *AREA)

        # assert
        bands = [sh for sh in page.s.shapes if sh.height == Pt(6)]
        assert (texts(page), [sh.left for sh in bands]) == (
            ["速さ", "2 倍", "安さ"],
            [Pt(44), Pt(44 + 427 + 18)],
        )


class TestDFlow:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_flow

        return d_flow

    def test_joins_steps_with_arrows(self, target, page):
        # arrange
        from pptx.oxml.ns import qn

        slide = {
            "flow": [{"label": "集める", "detail": "録画"}, {"label": "作る"}, {"label": "配る"}]
        }

        # act
        target(page, slide, *AREA)

        # assert
        assert (
            texts(page),
            [ln.line._ln.find(qn("a:tailEnd")).get("type") for ln in lines(page)],
        ) == (["集める", "録画", "作る", "配る"], ["triangle", "triangle"])


class TestRing:
    @pytest.fixture
    def target(self):
        from digestlib.deck import ring

        return ring

    def test_returns_center_and_joins_items_to_it(self, target, page):
        # arrange
        from pptx.util import Pt

        items = [{"label": "A"}, {"label": "B", "detail": "b"}]

        # act
        actual = target(page, 0, 0, 800, 400, items, False)

        # assert
        assert (actual, [(ln.begin_x, ln.begin_y) for ln in lines(page)], texts(page)) == (
            (400.0, 200.0),
            [(Pt(400), Pt(200))] * 2,
            ["A", "B", "b"],
        )


class TestDCycle:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_cycle

        return d_cycle

    def test_puts_items_on_oval_with_arrowheads(self, target, page):
        # arrange
        from pptx.enum.shapes import MSO_SHAPE

        slide = {"cycle": [{"label": "計画"}, {"label": "実行"}, {"label": "確認"}]}

        # act
        target(page, slide, *AREA)

        # assert
        kinds = [sh.auto_shape_type for sh in page.s.shapes]
        assert (
            texts(page),
            kinds.count(MSO_SHAPE.OVAL),
            kinds.count(MSO_SHAPE.ISOSCELES_TRIANGLE),
            len(lines(page)),
        ) == (["計画", "実行", "確認"], 1, 3, 0)


class TestDHub:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_hub

        return d_hub

    def test_puts_center_circle_over_spokes(self, target, page):
        # arrange
        from pptx.util import Pt

        slide = {"hub": {"center": {"label": "核"}, "items": [{"label": "A"}, {"label": "B"}]}}

        # act
        target(page, slide, *AREA)

        # assert
        center = page.s.shapes[-1]
        assert (texts(page), len(lines(page)), center.left, center.top, center.width) == (
            ["A", "B", "核"],
            2,
            Pt(44 + 436 - 56),
            Pt(100 + 190 - 56),
            Pt(112),
        )


class TestDLayers:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_layers

        return d_layers

    def test_widens_layers_toward_bottom(self, target, page):
        # arrange
        from pptx.util import Pt

        slide = {"layers": [{"label": "上", "detail": "説明"}, {"label": "下"}]}

        # act
        target(page, slide, *AREA)

        # assert
        frames = [sh for sh in page.s.shapes if sh.line.fill.type == 1]
        assert (texts(page), [sh.width for sh in frames]) == (
            ["上", "説明", "下"],
            [Pt(872 * 0.68), Pt(872)],
        )


class TestDMatrix:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_matrix

        return d_matrix

    def test_puts_four_cells_with_axes(self, target, page):
        # arrange
        from pptx.util import Pt

        slide = {
            "matrix": {
                "x": {"low": "安い", "high": "高い"},
                "y": {"low": "遅い", "high": "速い"},
                "cells": [
                    {"label": "一", "text": "本命", "pick": True},
                    {"label": "二"},
                    {"label": "三"},
                    {"label": "四"},
                ],
            }
        }

        # act
        target(page, slide, *AREA)

        # assert
        widths = [sh.line.width for sh in page.s.shapes if sh.line.fill.type == 1][:6]
        assert (texts(page), len(lines(page)), widths) == (
            ["一", "本命", "二", "三", "四", "速い", "遅い", "安い", "高い"],
            2,
            [Pt(3), Pt(1.25), Pt(1.25), Pt(1.25), Pt(2), Pt(2)],
        )


class TestDCompare:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_compare

        return d_compare

    def test_puts_two_columns_colored_by_tone(self, target, page):
        # arrange
        from pptx.enum.dml import MSO_THEME_COLOR

        slide = {
            "columns": [
                {"heading": "前", "tone": "bad", "items": ["遅い"]},
                {"heading": "後", "items": ["速い", "安い"]},
            ]
        }

        # act
        target(page, slide, *AREA)

        # assert
        heads = [sh for sh in page.s.shapes if sh.text_frame.text in ("前", "後")]
        assert (texts(page), [sh.fill.fore_color.theme_color for sh in heads]) == (
            ["前", "遅い", "後", "速い\n安い"],
            [MSO_THEME_COLOR.ACCENT_3, MSO_THEME_COLOR.BACKGROUND_2],
        )


class TestDTimeline:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_timeline

        return d_timeline

    @pytest.mark.parametrize(
        ("events", "expected"),
        [
            (
                [
                    {"when": "1月", "label": "開始", "detail": "準備"},
                    {"when": "2月", "label": "公開"},
                ],
                (["1月", "開始", "準備", "2月", "公開"], [(44, 916, False)]),
            ),
            (
                [{"when": "1月", "label": "開始"}, {"when": "2月", "label": "公開", "plan": True}],
                (["1月", "開始", "2月", "公開"], [(44, 480, False), (480, 916, True)]),
            ),
            (
                [{"when": "3月", "label": "拡大", "plan": True}],
                (["3月", "拡大"], [(44, 916, True)]),
            ),
        ],
    )
    def test_draws_done_part_solid_and_planned_part_dashed(self, target, page, events, expected):
        # act
        target(page, {"timeline": events}, *AREA)

        # assert
        actual = (
            texts(page),
            [
                (ln.begin_x / 12700, ln.end_x / 12700, ln.line.dash_style is not None)
                for ln in lines(page)
            ],
        )
        assert actual == expected


class TestDTree:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_tree

        return d_tree

    def test_puts_parent_children_leaves_and_actions(self, target, page):
        # arrange
        from pptx.oxml.ns import qn

        slide = {
            "tree": {
                "label": "根",
                "children": [
                    {
                        "label": "枝1",
                        "detail": "補足",
                        "children": [{"label": "葉1"}, {"label": "葉2"}],
                        "action": "打ち手",
                    },
                    {"label": "枝2"},
                ],
            }
        }

        # act
        target(page, slide, *AREA)

        # assert
        arrows = [ln for ln in lines(page) if ln.line._ln.find(qn("a:tailEnd")) is not None]
        assert (texts(page), len(lines(page)), len(arrows)) == (
            ["葉1", "葉2", "枝1", "補足", "打ち手", "枝2", "根"],
            13,
            1,
        )
