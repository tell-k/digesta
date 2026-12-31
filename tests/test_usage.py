import json
import os
import re
import sys

import pytest


def user(timestamp, content):
    """ユーザー発言の 1 行"""
    return {"type": "user", "timestamp": timestamp, "message": {"content": content}}


def assistant(timestamp, model, **usage):
    """応答の 1 行"""
    return {
        "type": "assistant",
        "timestamp": timestamp,
        "message": {"usage": usage, "model": model},
    }


ROWS = [
    user("t1", "前の依頼"),
    assistant("t2", "opus", input_tokens=1000, output_tokens=100),
    user("t3", [{"type": "text", "text": "012 の議事録を作って"}, "画像"]),
    {"type": "user", "timestamp": "t4", "message": {"content": None}},
    assistant(
        "t5",
        "opus",
        input_tokens=2000,
        cache_creation_input_tokens=4000,
        cache_read_input_tokens=None,
        output_tokens=200,
    ),
    {"type": "assistant", "timestamp": "t6", "message": {"content": "使用量なし"}},
    {"type": "summary"},
    assistant("t7", "haiku", cache_read_input_tokens=6000, output_tokens=300),
    assistant(None, None, output_tokens=5000),
]


@pytest.fixture
def record(tmp_path):
    """セッションの記録(.jsonl)。途中に JSON でない行が混じる"""
    f = tmp_path / "session.jsonl"
    lines = [json.dumps(r, ensure_ascii=False) for r in ROWS]
    f.write_text("\n".join([lines[0], "壊れた行", *lines[1:]]) + "\n", encoding="utf-8")
    return f


class TestMain:
    @pytest.fixture
    def target(self):
        from usage import main

        return main

    def test_sums_usage_of_whole_record(self, target, record, monkeypatch, capsys):
        # arrange
        monkeypatch.setattr(sys, "argv", ["usage.py", str(record)])

        # act
        target()

        # assert
        expected = (
            "記録: session.jsonl\n"
            "応答回数: 4\n"
            "  input_tokens                        3,000\n"
            "  cache_creation_input_tokens         4,000\n"
            "  cache_read_input_tokens             6,000\n"
            "  output_tokens                       5,600\n"
            "1 応答あたりの文脈(読み直し): 約 3,250 トークン\n"
            "従量換算の目安: $0.55(Opus 系の単価を仮定。Max プランなら請求なし)\n"
            "モデル: haiku, opus\n"
        )
        assert capsys.readouterr().out == expected

    def test_sums_usage_since_first_matching_request(self, target, record, monkeypatch, capsys):
        # arrange
        monkeypatch.setattr(sys, "argv", ["usage.py", "--since", "議事録", str(record)])

        # act
        target()

        # assert
        expected = (
            "記録: session.jsonl(「議事録」以降)\n"
            "応答回数: 2\n"
            "  input_tokens                        2,000\n"
            "  cache_creation_input_tokens         4,000\n"
            "  cache_read_input_tokens             6,000\n"
            "  output_tokens                         500\n"
            "1 応答あたりの文脈(読み直し): 約 6,000 トークン\n"
            "従量換算の目安: $0.15(Opus 系の単価を仮定。Max プランなら請求なし)\n"
            "モデル: haiku, opus\n"
        )
        assert capsys.readouterr().out == expected

    def test_exits_when_since_has_no_value(self, target, record, monkeypatch):
        # arrange
        monkeypatch.setattr(sys, "argv", ["usage.py", str(record), "--since"])

        # act
        with pytest.raises(SystemExit) as e:
            target()

        # assert
        assert str(e.value) == "--since には、依頼文の一部を続けて書く"

    def test_exits_when_no_request_matches(self, target, record, monkeypatch):
        # arrange
        monkeypatch.setattr(sys, "argv", ["usage.py", str(record), "--since", "どこにもない"])

        # act
        with pytest.raises(SystemExit) as e:
            target()

        # assert
        assert str(e.value) == "「どこにもない」を含むユーザー発言が見つからない"


class TestMainWithoutRecord:
    @pytest.fixture
    def target(self):
        from usage import main

        return main

    @pytest.fixture
    def project(self, tmp_path, monkeypatch):
        """ホームと作業フォルダを tmp_path に向け、このプロジェクトの記録の置き場所を返す"""
        home, cwd = tmp_path / "home", tmp_path / "work dir"
        cwd.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.setenv("USERPROFILE", str(home))
        monkeypatch.chdir(cwd)
        monkeypatch.setattr(sys, "argv", ["usage.py"])
        return home / ".claude/projects" / re.sub(r"[^A-Za-z0-9]", "-", str(cwd))

    def test_uses_latest_record_of_project(self, target, project, capsys):
        # arrange
        project.mkdir(parents=True)
        for name, mtime in (("b.jsonl", 100), ("a.jsonl", 200), ("c.txt", 300)):
            (project / name).write_text("", encoding="utf-8")
            os.utime(project / name, (mtime, mtime))

        # act
        target()

        # assert
        assert capsys.readouterr().out.splitlines()[:2] == ["記録: a.jsonl", "応答回数: 0"]

    @pytest.mark.parametrize("exists", [False, True])
    def test_exits_when_project_has_no_record(self, target, project, exists):
        # arrange
        if exists:
            project.mkdir(parents=True)

        # act
        with pytest.raises(SystemExit) as e:
            target()

        # assert
        expected = (
            f"セッションの記録が見つからない: {project}"
            "(cd でプロジェクトのフォルダに移動して実行する)"
        )
        assert str(e.value) == expected
