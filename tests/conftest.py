import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/digesta/scripts"))


@pytest.fixture(autouse=True)
def no_local(tmp_path, monkeypatch):
    """手元の拡張(~/.config/digesta/local.py)を読まない。書きたいテストは、返したパスに書く"""
    from digestlib import common

    f = tmp_path / "local.py"
    monkeypatch.setattr(common, "LOCAL", f)
    return f
