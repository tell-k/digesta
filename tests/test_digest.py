import sys
from pathlib import Path

import pytest


class TestMain:
    @pytest.fixture
    def target(self):
        from digest import main

        return main

    def test_runs_command_with_meeting_and_options(self, target, tmp_path, monkeypatch):
        # arrange
        import digest

        calls = []
        env_dirs = []
        monkeypatch.setattr(digest, "ENV_DIRS", env_dirs)
        monkeypatch.setattr(digest, "cmd_grid", lambda ep, a: calls.append((ep.root, a)))
        monkeypatch.setattr(
            sys, "argv", ["digest.py", "grid", str(tmp_path), "12", "34", "--force"]
        )
        monkeypatch.chdir(tmp_path)

        # act
        target()

        # assert
        root, a = calls[0]
        expected = {
            "root": tmp_path,
            "env_dirs": [tmp_path, tmp_path.parent, Path.cwd()],
            "cmd": "grid",
            "args": ["12", "34"],
            "force": True,
            "step": 150,
        }
        actual = {
            "root": root,
            "env_dirs": env_dirs,
            "cmd": a.cmd,
            "args": a.args,
            "force": a.force,
            "step": a.step,
        }
        assert expected == actual
