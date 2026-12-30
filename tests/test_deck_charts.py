import pytest


@pytest.fixture
def page():
    """白紙のスライドに部品を置く Page"""
    from digestlib.deck import H, Page, W
    from pptx import Presentation
    from pptx.util import Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Pt(W), Pt(H)
    return Page(prs.slides.add_slide(prs.slide_layouts[6]), "1 枚目")


def texts(page):
    """スライドに書かれた文を、置いた順に返す"""
    return [sh.text_frame.text for sh in page.s.shapes if sh.has_text_frame and sh.text_frame.text]


def names(page, *heads):
    """名前が heads のどれかで始まる部品の名前を、置いた順に返す"""
    return [sh.name for sh in page.s.shapes if sh.name.startswith(heads)]


def frames(page):
    """文字枠でも線でもない図形のうち、上の帯(高さ 4)を除いたものの (左, 上, 幅, 高さ)"""
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    return [
        tuple(round(v.pt) for v in (sh.left, sh.top, sh.width, sh.height))
        for sh in page.s.shapes
        if sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and round(sh.height.pt) != 4
    ]


class TestDWaterfall:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_waterfall

        return d_waterfall

    def test_draws_bars_with_running_total(self, target, page):
        # arrange
        s = {
            "unit": "億",
            "waterfall": [
                {"label": "前期", "value": 100},
                {"label": "増収", "value": "+30", "hi": True},
                {"label": "費用", "value": -20, "plan": True},
                {"label": "今期", "total": True},
            ],
        }

        # act
        target(page, s, 0, 0, 800, 300)

        # assert
        expected = (
            ["棒 前期", "棒 増収", "棒 費用", "棒 今期"],
            ["100億", "前期", "+30億", "増収", "−20億", "費用", "110億", "今期"],
        )
        assert expected == (names(page, "棒"), texts(page))

    def test_draws_target_line_with_its_label(self, target, page):
        # arrange
        s = {
            "target": {"label": "目標", "value": 150},
            "waterfall": [
                {"label": "前期", "value": 100},
                {"label": "今期", "total": True, "text": "約100"},
            ],
        }

        # act
        target(page, s, 0, 0, 800, 300)

        # assert
        assert texts(page) == ["目標\n150", "100", "前期", "約100", "今期"]


class TestSpread:
    @pytest.fixture
    def target(self):
        from digestlib.deck import spread

        return spread

    def test_moves_overlapping_labels_apart(self, target):
        # arrange
        ends = [[12, 20, "下"], [10, 20, "上"]]

        # act
        target(ends)

        # assert
        assert ends == [[1, 20, "上"], [21, 20, "下"]]

    def test_keeps_empty_list(self, target):
        # arrange
        ends = []

        # act
        target(ends)

        # assert
        assert ends == []


class TestDLine:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_line

        return d_line

    def test_draws_single_series(self, target, page):
        # arrange
        s = {"line": {"x": [1, 2, 3], "series": [{"label": "A", "values": [10, 20, 30]}]}}

        # act
        target(page, s, 0, 0, 800, 300)

        # assert
        expected = (["線 A"], ["0", "10", "20", "30", "1", "2", "3", "A 30"])
        assert expected == (names(page, "線", "期間", "吹き出し"), texts(page))

    def test_draws_span_target_plan_and_callout(self, target, page):
        # arrange
        s = {
            "unit": "%",
            "line": {
                "x": ["4月", "5月", "6月", "7月"],
                "span": {"from": "5月", "to": "6月", "label": "施策"},
                "target": {"label": "目標", "value": 50},
                "plan_from": "6月",
                "series": [
                    {"label": "他社", "values": [10, None, 20, 25]},
                    {"label": "自社", "hi": True, "values": [20, 30, 40, 45]},
                ],
                "callout": {"x": "5月", "series": "自社", "text": "ここで<mark>改善</mark>"},
            },
        }

        # act
        target(page, s, 0, 0, 800, 300)

        # assert
        expected = (
            ["期間", "線 他社", "線 自社", "線 自社", "吹き出し"],
            ["施策", "0", "20", "40", "60", "4月", "5月", "6月", "7月", "20%"]
            + ["目標 50%", "自社 45%", "他社 25%", "ここで改善"],
        )
        assert expected == (names(page, "線", "期間", "吹き出し"), texts(page))

    def test_puts_callout_on_first_series_when_none_is_highlighted(self, target, page):
        # arrange
        s = {
            "line": {
                "x": [1, 2, 3],
                "series": [{"label": "A", "values": [None, 20, 30]}],
                "callout": {"x": 2, "text": "注目"},
            }
        }

        # act
        target(page, s, 0, 0, 800, 300)

        # assert
        expected = (["線 A", "吹き出し"], "注目")
        assert expected == (names(page, "線", "期間", "吹き出し"), texts(page)[-1])


class TestDRoadmap:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_roadmap

        return d_roadmap

    def test_draws_current_period_and_legend(self, target, page):
        # arrange
        s = {
            "roadmap": {
                "periods": ["Q1", "Q2", "Q3"],
                "now": "Q2",
                "rows": [
                    {
                        "label": "開発",
                        "items": [
                            {"label": "設計", "from": "Q1", "done": True},
                            {"label": "実装", "from": "Q2", "to": "Q3", "hi": True},
                        ],
                    }
                ],
            }
        }

        # act
        target(page, s, 0, 0, 800, 300)

        # assert
        expected = (["今の時期"], ["Q1", "Q2", "Q3", "開発", "設計", "実装", "済み", "予定"])
        assert expected == (names(page, "今の時期"), texts(page))

    def test_omits_legend_when_nothing_is_done(self, target, page):
        # arrange
        s = {
            "roadmap": {
                "periods": ["Q1", "Q2"],
                "rows": [{"label": "開発", "items": [{"label": "設計", "from": "Q1"}]}],
            }
        }

        # act
        target(page, s, 0, 0, 800, 300)

        # assert
        expected = ([], ["Q1", "Q2", "開発", "設計"])
        assert expected == (names(page, "今の時期"), texts(page))


class TestDPlot:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_plot

        return d_plot

    def test_draws_zone_split_and_sized_points(self, target, page):
        # arrange
        s = {
            "plot": {
                "x": {"label": "費用", "unit": "万円", "max": 100},
                "y": {"label": "効果"},
                "zone": {"x": [10, 40], "y": [5, 9], "label": "狙い"},
                "split": {"x": 50, "y": 5, "names": ["a", "b", "c", "d"]},
                "points": [
                    {"label": "A", "x": 20, "y": 8, "size": 4, "hi": True, "detail": "主力"},
                    {"label": "B", "x": 80, "y": 2, "size": 1},
                ],
            }
        }

        # act
        target(page, s, 0, 0, 800, 300)

        # assert
        expected = (
            ["範囲", "点 A", "点 B"],
            ["狙い", "効果", "費用(万円)", "0", "100", "0", "10"]
            + ["a", "b", "c", "d", "A", "主力", "B"],
        )
        assert expected == (names(page, "範囲", "点"), texts(page))

    def test_sizes_points_by_highlight_when_no_size_is_given(self, target, page):
        # arrange
        s = {
            "plot": {
                "x": {"label": "X"},
                "y": {"label": "Y", "unit": "点"},
                "points": [
                    {"label": "P", "x": 1, "y": 2, "hi": True},
                    {"label": "Q", "x": 3, "y": 4},
                ],
            }
        }

        # act
        target(page, s, 0, 0, 800, 300)

        # assert
        expected = (
            {"点 P": 22, "点 Q": 16},
            ["Y(点)", "X", "0", "3", "0", "4", "P", "Q"],
        )
        actual = (
            {sh.name: round(sh.width.pt) for sh in page.s.shapes if sh.name.startswith("点")},
            texts(page),
        )
        assert expected == actual


class TestDBoard:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_board

        return d_board

    def test_places_nine_cells_on_canvas(self, target, page):
        # arrange
        cells = [{"label": f"c{i}"} for i in range(1, 10)]
        cells[0] |= {"hi": True, "items": ["要点"]}

        # act
        target(page, {"board": {"layout": "canvas", "cells": cells}}, 0, 0, 992, 262)

        # assert
        expected = (
            [
                (0, 0, 192, 192),
                (200, 0, 192, 92),
                (200, 100, 192, 92),
                (400, 0, 192, 192),
                (600, 0, 192, 92),
                (600, 100, 192, 92),
                (800, 0, 192, 192),
                (0, 200, 492, 62),
                (500, 200, 492, 62),
            ],
            ["c1", "要点", "c2"],
        )
        assert expected == (frames(page), texts(page)[:3])

    def test_points_four_forces_to_center(self, target, page):
        # arrange
        cells = [{"label": k} for k in ("競合", "新規", "売り手", "買い手", "代替")]

        # act
        target(page, {"board": {"layout": "forces", "cells": cells}}, 0, 0, 266, 278)

        # assert
        expected = (
            [(100, 100, 66, 78), (100, 0, 66, 78), (0, 100, 66, 78), (200, 100, 66, 78)]
            + [(100, 200, 66, 78)],
            [(133, 78, 133, 100), (66, 139, 100, 139), (200, 139, 166, 139), (133, 200, 133, 178)],
        )
        actual = (
            frames(page),
            [
                tuple(round(v.pt) for v in (sh.begin_x, sh.begin_y, sh.end_x, sh.end_y))
                for sh in page.s.shapes
                if sh.name.startswith("Connector")
            ],
        )
        assert expected == actual

    @pytest.mark.parametrize(
        "count, h, expected",
        [
            (4, 192, [(0, 0, 92, 92), (100, 0, 92, 92), (0, 100, 92, 92), (100, 100, 92, 92)]),
            (2, 400, [(0, 75, 92, 250), (100, 75, 92, 250)]),
        ],
    )
    def test_places_cells_on_grid(self, target, page, count, h, expected):
        # arrange
        cells = [{"label": f"c{i}"} for i in range(count)]

        # act
        target(page, {"board": {"cells": cells}}, 0, 0, 192, h)

        # assert
        assert frames(page) == expected


class TestPoly:
    @pytest.fixture
    def target(self):
        from digestlib.deck import poly

        return poly

    @pytest.mark.parametrize("name, expected", [("三角", "三角"), (None, "Freeform 1")])
    def test_draws_filled_shape(self, target, page, name, expected):
        # act
        target(page, [(0, 0), (100, 0), (50, 80)], "acc", name)

        # assert
        sh = page.s.shapes[0]
        actual = (
            sh.name,
            round(sh.width.pt),
            round(sh.height.pt),
            str(sh.fill.fore_color.theme_color),
        )
        assert (expected, 100, 80, "ACCENT_1 (5)") == actual


class TestPct:
    @pytest.fixture
    def target(self):
        from digestlib.deck import pct

        return pct

    @pytest.mark.parametrize(
        "a, b, expected",
        [(1, 30, "3.3%"), (5, 100, "5%"), (1, 2, "50%"), (1, 0, "0%")],
    )
    def test_formats_ratio(self, target, a, b, expected):
        # act
        actual = target(a, b)

        # assert
        assert actual == expected


class TestDFunnel:
    @pytest.fixture
    def target(self):
        from digestlib.deck import d_funnel

        return d_funnel

    def test_draws_stages_with_conversion_rate(self, target, page):
        # arrange
        s = {
            "unit": "人",
            "funnel": [
                {"label": "訪問", "value": 1000, "detail": "月間"},
                {"label": "購入", "value": 50, "hi": True, "text": "50件"},
            ],
        }

        # act
        target(page, s, 0, 0, 800, 300)

        # assert
        expected = (
            ["段 訪問", "段 購入"],
            ["訪問", "月間", "1,000人", "購入", "50件", "↓ 5%"],
        )
        assert expected == (names(page, "段"), texts(page))
