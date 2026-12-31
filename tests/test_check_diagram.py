import pytest

# 種類ごとの、誤りのない図解のデータ(kind は種類の名前から補う)
VALID = {
    "cycle": {
        "cycle": [
            {"label": "計画", "detail": "決める", "icon": "flag"},
            {"label": "項目1"},
            {"label": "項目2"},
        ]
    },
    "hub": {
        "hub": {
            "center": {"label": "中心"},
            "items": [{"label": "項目1"}, {"label": "項目2"}, {"label": "項目3"}],
        }
    },
    "layers": {"layers": [{"label": "項目1"}, {"label": "項目2"}]},
    "matrix": {
        "matrix": {
            "x": {"low": "小", "high": "大"},
            "y": {"low": "低", "high": "高"},
            "cells": [
                {"label": "A", "pick": True},
                {"label": "項目1"},
                {"label": "項目2"},
                {"label": "項目3"},
            ],
        }
    },
    "flow": {"flow": [{"label": "項目1"}, {"label": "項目2"}, {"label": "項目3"}]},
    "compare": {
        "columns": [
            {"heading": "これまで", "items": ["手作業"], "tone": "bad"},
            {"heading": "これから", "items": ["自動"], "tone": "good"},
        ]
    },
    "cards": {"cards": [{"heading": "A", "text": "説明"}, {"heading": "B"}]},
    "bars": {
        "bars": [{"label": "A", "value": "1,200", "hi": True}, {"label": "B", "value": 800}],
        "diff": {"from": "A", "to": "B"},
    },
    "share": {"share": [{"label": "A", "value": 60}, {"label": "B", "value": 40}]},
    "stats": {"stats": [{"label": "売上", "value": "12 億円", "note": "前年比"}]},
    "timeline": {
        "timeline": [
            {"label": "項目1", "when": "4月"},
            {"label": "項目2", "when": "4月"},
            {"label": "項目3", "when": "4月"},
        ]
    },
    "tree": {
        "tree": {
            "label": "親",
            "children": [{"label": "子1", "children": [{"label": "孫"}]}, {"label": "子2"}],
        }
    },
    "table": {
        "table": {
            "columns": ["件数", "評価"],
            "so": "言えること",
            "heat": True,
            "rows": [
                {"label": "A", "cells": [10, "○"], "so": "多い", "hi": True},
                {"label": "B", "cells": [None, "×"]},
            ],
        },
        "note": "○ 達成 × 未達",
    },
    "waterfall": {
        "waterfall": [
            {"label": "期首", "value": 100},
            {"label": "減", "value": -30},
            {"label": "小計", "total": True},
            {"label": "増", "value": 10},
            {"label": "期末", "value": 80, "total": True},
        ],
        "target": {"label": "目標", "value": 90},
    },
    "line": {
        "line": {
            "x": ["1月", "2月", "3月"],
            "series": [{"label": "A", "values": [1, None, 3], "hi": True}],
            "min": 0,
            "plan_from": "2月",
            "span": {"label": "繁忙期", "from": "1月", "to": "3月"},
            "callout": {"text": "ここで伸びた", "x": "3月", "series": "A"},
            "target": {"label": "目標", "value": 2},
        }
    },
    "roadmap": {
        "roadmap": {
            "periods": ["Q1", "Q2", "Q3"],
            "now": "Q2",
            "rows": [
                {
                    "label": "開発",
                    "items": [
                        {"label": "設計", "from": "Q1", "to": "Q2"},
                        {"label": "公開", "from": "Q3"},
                    ],
                }
            ],
        }
    },
    "plot": {
        "plot": {
            "x": {"label": "費用", "min": 0, "max": 10},
            "y": {"label": "効果"},
            "points": [
                {"label": "A", "x": 1, "y": 2, "size": 3},
                {"label": "B", "x": 4, "y": 5, "size": 2},
            ],
            "zone": {"label": "狙い目", "x": [0, 5], "y": [1, 6]},
            "split": {"x": 5, "y": 5, "names": ["a", "b", "c", "d"]},
        },
        "note": "円の大きさは売上高",
    },
    "voices": {
        "voices": {
            "stats": [{"label": "満足", "value": "82%"}],
            "quotes": [{"text": "助かった", "who": "参加者", "tone": "good"}],
        }
    },
    "board": {
        "board": {
            "layout": "forces",
            "cells": [
                {"label": "競合", "items": ["多い"]},
                {"label": "項目1"},
                {"label": "項目2"},
                {"label": "項目3"},
                {"label": "項目4"},
            ],
        }
    },
    "funnel": {
        "funnel": [
            {"label": "段0", "value": 100},
            {"label": "段1", "value": 100},
            {"label": "段2", "value": 40},
        ]
    },
    "stack": {
        "stack": {
            "series": ["国内", "海外"],
            "hi": "海外",
            "bars": [
                {"label": "2024", "values": [1, 2], "width": 1},
                {"label": "2025", "values": [3, None], "width": 2},
            ],
        }
    },
    "combo": {
        "combo": {
            "x": ["1月", "2月"],
            "bars": {"label": "売上", "values": [1, 2]},
            "line": {"label": "利益率", "values": [None, 3]},
            "hi": "1月",
            "plan_from": "2月",
        }
    },
    "tornado": {
        "tornado": {
            "base": {"label": "基準", "value": 100},
            "items": [
                {"label": "単価", "low": 50, "high": 150},
                {"label": "数量", "low": 90, "high": 120},
            ],
        }
    },
    "lanes": {
        "lanes": {
            "lanes": ["営業", "開発"],
            "steps": [
                {"label": "受注", "lane": "営業"},
                {"label": "実装", "lane": "開発"},
                {"label": "納品", "lane": "営業"},
            ],
        }
    },
    "branch": {
        "branch": {
            "question": "予算はあるか",
            "options": [{"label": "進める", "when": "はい"}, {"label": "見送る", "when": "いいえ"}],
        }
    },
    "marks": {
        "marks": {
            "image": "shots/a.png",
            "items": [{"label": "ここ", "x": 10, "y": 10, "w": 20, "h": 20}],
        },
        "note": "出典: 管理画面",
    },
    "bullets": {"bullets": ["図解ではない種類は何も調べない"]},
}

# 誤りのある図解のデータと、返るはずの (エラー一覧, 警告一覧)
INVALID = {
    "cycle-missing": ({"kind": "cycle"}, (["cycle に cycle(リスト)がない"], [])),
    "cycle-broken-items": (
        {"kind": "cycle", "cycle": ["文字列だけ", {"label": "計画", "detail": ["リスト"]}]},
        (
            [
                "cycle の 1 個目に label がない(「: 」を含むなら引用符で囲む)",
                "cycle の 2 個目に文字列でない項目がある(「: 」を含むなら引用符で囲む)",
            ],
            ["cycle が 2 個(目安 3〜6 個)"],
        ),
    ),
    "hub-missing": (
        {"kind": "hub"},
        (["hub に center.label(中心の名前)がない", "hub に hub.items(リスト)がない"], []),
    ),
    "matrix-missing": ({"kind": "matrix"}, (["matrix に matrix(x・y・cells)がない"], [])),
    "matrix-no-axis-and-three-cells": (
        {
            "kind": "matrix",
            "matrix": {
                "x": {"low": "小", "high": "大"},
                "cells": [{"label": "項目1"}, {"label": "項目2"}, {"label": "項目3"}],
            },
        },
        (
            [
                "matrix.y に low と high(軸の両端)がない",
                "matrix.cells はちょうど 4 個(左上・右上・左下・右下の順)",
            ],
            [],
        ),
    ),
    "matrix-two-picks": (
        {
            "kind": "matrix",
            "matrix": {
                "x": {"low": "小", "high": "大"},
                "y": {"low": "低", "high": "高"},
                "cells": [
                    {"label": "項目1", "pick": True},
                    {"label": "項目2", "pick": True},
                    {"label": "項目3", "pick": True},
                    {"label": "項目4", "pick": True},
                ],
            },
        },
        (["matrix.cells の pick は 1 つまで(強調は 1 つの図に 1 つ)"], []),
    ),
    "compare-three-columns": (
        {
            "kind": "compare",
            "columns": [{"label": "項目1"}, {"label": "項目2"}, {"label": "項目3"}],
        },
        (["compare の columns はちょうど 2 個"], []),
    ),
    "compare-broken-columns": (
        {
            "kind": "compare",
            "columns": [
                {"heading": "A", "items": [], "tone": "great"},
                {"heading": "B", "items": ["1", "2", "3", "4", "5"]},
            ],
        },
        (
            [
                "columns の 1 個目の items が文字列のリストになっていない",
                "columns の 1 個目の tone は good / bad / neutral のどれか",
            ],
            ["columns の 2 個目の items が 5 個(目安 1〜4 個)"],
        ),
    ),
    "compare-two-good": (
        {
            "kind": "compare",
            "columns": [
                {"heading": "A", "items": ["1"], "tone": "good"},
                {"heading": "B", "items": ["2"], "tone": "good"},
            ],
        },
        (["columns の tone: good は 1 つまで(強調は 1 つの図に 1 つ)"], []),
    ),
    "bars-broken": (
        {
            "kind": "bars",
            "bars": [
                {"label": "A", "value": "多い", "hi": True},
                {"label": "B", "value": 2, "hi": True},
            ],
            "target": {"label": "目標"},
            "diff": {"from": "A", "to": "A"},
        },
        (
            [
                "bars の 1 個目の value が数でない(表示を変えたいなら text に書く)",
                "bars の hi は 1 つまで(強調は 1 つの図に 1 つ)",
                "target には label(例 目標)と value(数)を書く",
                "diff の from と to には、bars の違う 2 本の label を書く",
            ],
            ["target と diff の両方がある(比べる物差しは 1 つの図に 1 つ)"],
        ),
    ),
    "stats-no-value": (
        {"kind": "stats", "stats": [{"label": "項目1"}]},
        (["stats の 1 個目に value(大きく出す数字)がない"], []),
    ),
    "timeline-no-when": (
        {
            "kind": "timeline",
            "timeline": [{"label": "項目1"}, {"label": "項目2"}, {"label": "項目3"}],
        },
        (
            [
                "timeline の 1 個目に when(いつ)がない",
                "timeline の 2 個目に when(いつ)がない",
                "timeline の 3 個目に when(いつ)がない",
            ],
            [],
        ),
    ),
    "tree-no-label": (
        {"kind": "tree", "tree": {"children": [{"label": "項目1"}, {"label": "項目2"}]}},
        (["tree に label(親の名前)がない"], []),
    ),
    "tree-three-levels": (
        {
            "kind": "tree",
            "tree": {
                "label": "親",
                "children": [
                    {
                        "label": "子1",
                        "children": [{"label": "孫", "children": [{"label": "項目1"}]}],
                    },
                    {"label": "子2"},
                ],
            },
        },
        (["tree は 2 段まで(孫の下に children を書けない)"], []),
    ),
    "table-missing": (
        {"kind": "table"},
        (["table に columns(列の見出しのリスト)がない", "table に table.rows(リスト)がない"], []),
    ),
    "table-broken": (
        {
            "kind": "table",
            "table": {
                "columns": ["a", "b", "c", "d", "e", "f"],
                "heat": True,
                "rows": [
                    {"label": "A", "cells": ["◎"], "so": "よい"},
                    {"label": "B", "cells": ["a", "b", "c", "d", "e", ["f"]]},
                ],
            },
        },
        (
            [
                "table.rows の 1 個目の cells が、columns と同じ 6 個のリストになっていない",
                "table.rows の 2 個目の cells に文字列でない項目がある(「: 」を含むなら引用符で囲む)",
                "table.heat は数の升がある表で使う",
            ],
            [
                "table の列が 6 個(目安 5 個まで)",
                "table.so(右端の列の見出し。例 言えること)がない",
                "table に ◎○△× があるが、note に印の意味がない(例 ◎ 1か月以内に効果が出る)",
            ],
        ),
    ),
    "waterfall-not-number": (
        {
            "kind": "waterfall",
            "waterfall": [
                {"label": "項目1", "value": "多い"},
                {"label": "項目2", "value": "多い"},
                {"label": "項目3", "value": "多い"},
            ],
        },
        (["waterfall の 1 個目の value が数でない"], []),
    ),
    "waterfall-wrong-total": (
        {
            "kind": "waterfall",
            "waterfall": [
                {"label": "期首", "value": 100},
                {"label": "減", "value": -30},
                {"label": "期末", "value": 50, "total": True},
            ],
            "target": "90",
        },
        (
            [
                "waterfall の 3 個目「期末」の value が 50 だが、ここまでの増減を足すと 70 になる(素材で確かめる)",
                "target には label(例 目標)と value(数)を書く",
            ],
            [],
        ),
    ),
    "waterfall-below-zero": (
        {
            "kind": "waterfall",
            "waterfall": [
                {"label": "期首", "value": 10},
                {"label": "減", "value": -20},
                {"label": "増", "value": 30},
            ],
        },
        (["waterfall の 2 個目で合計が 0 を下回る(この型では描けない)"], []),
    ),
    "line-missing": (
        {"kind": "line", "line": {"series": [{"label": "A", "values": "1, 2"}], "callout": "ここ"}},
        (
            [
                "line に x(時期のリスト。2〜24 個)がない",
                "line.series の 1 個目の values が、x と同じ 0 個の数のリストになっていない(ない値は null)",
                "line.callout には text(24 字まで)と、x にある時期の x を書く",
            ],
            [],
        ),
    ),
    "line-broken-options": (
        {
            "kind": "line",
            "line": {
                "x": ["1月", "2月"],
                "series": [{"label": "A", "values": [1, 2]}],
                "min": "低め",
                "plan_from": "9月",
                "span": {"label": "繁忙期", "from": "2月", "to": "1月"},
            },
        },
        (
            [
                "line.min が数でない",
                "line.plan_from の「9月」が x にない",
                "line.span には label と、x にある from・to(from が先)を書く",
            ],
            [],
        ),
    ),
    "line-negative-and-unknown-series": (
        {
            "kind": "line",
            "line": {
                "x": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13],
                "series": [{"label": "A", "values": [-1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]}],
                "callout": {"text": "ここ", "x": 1, "series": "Z"},
            },
        },
        (
            [
                "line.series の 1 個目に、縦軸の下端(line.min。既定 0)より小さい値がある",
                "line.callout.series の「Z」が series にない",
            ],
            ["line の x が 13 個(目安 12 個まで。横の文字が重なる)"],
        ),
    ),
    "line-below-min-and-empty-callout": (
        {
            "kind": "line",
            "line": {
                "x": ["1月", "2月"],
                "series": [{"label": "A", "values": [None, 2]}],
                "min": 3,
                "callout": {"text": "ここ", "x": "1月"},
            },
        },
        (
            [
                "line.series の 1 個目に、縦軸の下端(line.min。既定 0)より小さい値がある",
                "line.callout が指す時期に値がない",
            ],
            [],
        ),
    ),
    "roadmap-broken": (
        {
            "kind": "roadmap",
            "roadmap": {
                "periods": ["Q1", "Q1"],
                "now": "Q9",
                "rows": [
                    {
                        "label": "開発",
                        "items": [
                            {"label": "設計", "from": "Q1"},
                            {"label": "実装", "from": "Q1"},
                            {"label": "公開", "from": "Q5"},
                        ],
                    }
                ],
            },
        },
        (
            [
                "roadmap.periods は、重ならない時期の名前を 2〜12 個",
                "roadmap.now の「Q9」が periods にない",
                "roadmap の「実装」が、同じ行の別の項目と時期が重なっている(行を分ける)",
                "roadmap の「公開」の from・to が periods にない(from が先)",
            ],
            [],
        ),
    ),
    "plot-broken-axis-size-split": (
        {
            "kind": "plot",
            "plot": {
                "x": "費用",
                "y": {"label": "効果"},
                "points": [
                    {"label": "A", "x": 1, "y": "高い", "size": 3},
                    {"label": "B", "x": 2, "y": 1},
                ],
                "split": "中央",
            },
        },
        (
            [
                "plot.x に label(軸の名前)がない、または min・max が数でない",
                "plot.points の y が数でない項目がある",
                "plot.points の size は、書くなら全部の点に正の数で書く",
                "plot.split には x と y(分ける位置の数)を書く",
            ],
            [],
        ),
    ),
    "plot-out-of-range-zone-names": (
        {
            "kind": "plot",
            "plot": {
                "x": {"label": "費用", "max": 3},
                "y": {"label": "効果"},
                "points": [
                    {"label": "A", "x": 5, "y": 1, "size": 1},
                    {"label": "B", "x": 1, "y": 1, "size": 1},
                ],
                "zone": {"label": "狙い目", "x": [0, 1]},
                "split": {"x": 1, "y": 1, "names": ["a"]},
            },
        },
        (
            [
                "plot の x に、軸の範囲(min の既定は 0)の外の値がある",
                "plot.zone には label と、y: [下端, 上端] を書く",
                "plot.split.names はちょうど 4 個(左上・右上・左下・右下の順)",
            ],
            ["plot に size があるが、note に円の大きさの意味がない(例 円の大きさは売上高)"],
        ),
    ),
    "plot-negative": (
        {
            "kind": "plot",
            "plot": {
                "x": {"label": "費用"},
                "y": {"label": "効果"},
                "points": [{"label": "A", "x": -1, "y": 1}, {"label": "B", "x": 1, "y": 1}],
            },
        },
        (["plot の x に、軸の範囲(min の既定は 0)の外の値がある"], []),
    ),
    "voices-broken": (
        {
            "kind": "voices",
            "voices": {
                "stats": [{"label": "項目1"}],
                "quotes": [{"text": "助かった", "tone": "neutral"}],
            },
        },
        (
            [
                "voices.stats の 1 個目に value(大きく出す数字)がない",
                "voices.quotes の 1 個目の tone は good / bad のどちらか",
            ],
            [],
        ),
    ),
    "board-unknown-layout": (
        {
            "kind": "board",
            "board": {
                "layout": "grid",
                "cells": [{"label": "A", "items": "文字列"}, {"label": "B"}],
            },
        },
        (
            [
                "board.layout は canvas / forces のどちらか(省くと数に合わせた升目)",
                "board.cells の 1 個目の items が文字列のリストになっていない",
            ],
            [],
        ),
    ),
    "board-canvas-two-cells": (
        {
            "kind": "board",
            "board": {"layout": "canvas", "cells": [{"label": "項目1"}, {"label": "項目2"}]},
        },
        (["board の canvas は cells がちょうど 9 個"], []),
    ),
    "board-seven-cells": (
        {
            "kind": "board",
            "board": {
                "cells": [
                    {"label": "項目1"},
                    {"label": "項目2"},
                    {"label": "項目3"},
                    {"label": "項目4"},
                    {"label": "項目5"},
                    {"label": "項目6"},
                    {"label": "項目7"},
                ]
            },
        },
        ([], ["board.cells が 7 個(layout なしは 6 個まで)"]),
    ),
    "funnel-negative": (
        {
            "kind": "funnel",
            "funnel": [
                {"label": "項目1", "value": -1},
                {"label": "項目2", "value": -1},
                {"label": "項目3", "value": -1},
            ],
        },
        (["funnel の value は 0 以上の数で書く"], []),
    ),
    "funnel-increasing": (
        {
            "kind": "funnel",
            "funnel": [
                {"label": "段0", "value": 100},
                {"label": "段1", "value": 40},
                {"label": "段2", "value": 60},
            ],
        },
        (["funnel の value が途中で増えている(上から減っていく量だけを描ける)"], []),
    ),
    "stack-missing-series": (
        {
            "kind": "stack",
            "stack": {
                "hi": "海外",
                "bars": [
                    {"label": "2024", "values": [1]},
                    {"label": "2025", "values": [], "width": 1},
                ],
            },
        },
        (
            [
                "stack に series(積む項目の、重ならない名前のリスト)がない",
                "stack.hi の「海外」が series にない",
                "stack.bars の 1 個目の values が、series と同じ 0 個の 0 以上の数のリストになっていない",
                "stack.bars の width は、書くなら全部の棒に正の数で書く",
            ],
            [],
        ),
    ),
    "stack-six-series": (
        {
            "kind": "stack",
            "stack": {
                "series": ["a", "b", "c", "d", "e", "f"],
                "bars": [
                    {"label": "項目1", "values": [1, 1, 1, 1, 1, 1]},
                    {"label": "項目2", "values": [1, 1, 1, 1, 1, 1]},
                ],
            },
        },
        ([], ["stack の series が 6 個(目安 5 個まで。残りは「その他」にまとめる)"]),
    ),
    "combo-broken": (
        {
            "kind": "combo",
            "combo": {"x": ["1月"], "line": {"label": "利益率", "values": [None]}, "hi": "9月"},
        },
        (
            [
                "combo.x は、重ならない名前を 2〜12 個",
                "combo.bars には label と、x と同じ 1 個の数の values を書く(0 以上)",
                "combo.line には label と、x と同じ 1 個の数の values を書く(ない値は null)",
                "combo.hi の「9月」が x にない",
            ],
            [],
        ),
    ),
    "tornado-no-base": (
        {
            "kind": "tornado",
            "tornado": {
                "items": [
                    {"label": "項目1", "low": "低い", "high": 1},
                    {"label": "項目2", "low": "低い", "high": 1},
                ]
            },
        },
        (
            [
                "tornado に base(基準の結果の label と value)がない",
                "tornado.items の low と high には、前提を動かしたときの結果の数を書く",
            ],
            [],
        ),
    ),
    "tornado-base-without-value": (
        {
            "kind": "tornado",
            "tornado": {
                "base": {"label": "基準"},
                "items": [
                    {"label": "項目1", "low": 1, "high": 2},
                    {"label": "項目2", "low": 1, "high": 2},
                ],
            },
        },
        (["tornado.base には label(例 目標)と value(数)を書く"], []),
    ),
    "tornado-base-outside-and-unsorted": (
        {
            "kind": "tornado",
            "tornado": {
                "base": {"label": "基準", "value": 100},
                "items": [
                    {"label": "数量", "low": 90, "high": 95},
                    {"label": "単価", "low": 50, "high": 150},
                ],
            },
        },
        (
            ["tornado.items に、low と high の間に基準の値(base)が入らない項目がある"],
            ["tornado.items が、振れ幅の大きい順に並んでいない"],
        ),
    ),
    "lanes-missing-lanes": (
        {
            "kind": "lanes",
            "lanes": {"steps": [{"label": "項目1"}, {"label": "項目2"}, {"label": "項目3"}]},
        },
        (["lanes.lanes は、担当の名前を 2〜5 個"], []),
    ),
    "lanes-unknown-lane": (
        {
            "kind": "lanes",
            "lanes": {
                "lanes": ["営業", "開発"],
                "steps": [
                    {"label": "項目1", "lane": "経理"},
                    {"label": "項目2", "lane": "経理"},
                    {"label": "項目3", "lane": "経理"},
                ],
            },
        },
        (
            [
                "lanes.steps の「項目1」の lane が lanes.lanes にない",
                "lanes.steps の「項目2」の lane が lanes.lanes にない",
                "lanes.steps の「項目3」の lane が lanes.lanes にない",
            ],
            [],
        ),
    ),
    "branch-broken": (
        {"kind": "branch", "branch": {"options": [{"label": "項目1"}, {"label": "項目2"}]}},
        (
            [
                "branch に question(何を判断するか)がない",
                "branch.options に when(その行き先になる条件)がない項目がある(はい・いいえは引用符で囲む)",
            ],
            [],
        ),
    ),
    "marks-broken": (
        {
            "kind": "marks",
            "marks": {"items": [{"label": "ここ", "x": 90, "y": 10, "w": 20, "h": 20}]},
        },
        (
            [
                "marks に image(digest/ からの相対パス)がない",
                "marks.items の 1 個目の x・y・w・h は、画像の左上からの % の数で書く(画像の外に出さない)",
            ],
            ["marks に note(画像の出典)がない"],
        ),
    ),
}


class TestCheckDiagram:
    @pytest.fixture
    def target(self):
        from digestlib.check import check_diagram

        return check_diagram

    @pytest.mark.parametrize("kind", VALID)
    def test_returns_nothing_for_valid_slide(self, target, kind):
        # act
        actual = target({"kind": kind, **VALID[kind]})

        # assert
        assert actual == ([], [])

    @pytest.mark.parametrize("cell", [" ", "◎○"])
    def test_does_not_take_blank_or_longer_cell_as_mark(self, target, cell):
        # arrange
        rows = [{"label": "A", "cells": ["10", cell]}, {"label": "B", "cells": ["20", "良"]}]
        table = {"columns": ["件数", "評価"], "rows": rows}

        # act
        actual = target({"kind": "table", "table": table})

        # assert
        assert actual == ([], [])

    @pytest.mark.parametrize("name", INVALID)
    def test_returns_errors_and_warnings_for_invalid_slide(self, target, name):
        # arrange
        slide, expected = INVALID[name]

        # act
        actual = target(slide)

        # assert
        assert actual == expected
