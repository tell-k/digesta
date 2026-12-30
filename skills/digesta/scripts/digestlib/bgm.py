"""BGM"""

import functools
import math
import operator
import shutil
from pathlib import Path

from .common import die, dur_of, fresh, mark, run, sha
from .narration import gemini_audio


def cmd_bgm(ep, a, need=420):
    ep.need_digest()
    kind = ep.cfg["bgm"]
    if kind in ("none", None, False, ""):
        return None
    bd = ep.work / "bgm"
    bd.mkdir(exist_ok=True)
    src, long = bd / "bgm.wav", bd / "bgm_long.wav"
    if kind == "lyria":
        key = sha("lyria", ep.cfg["bgm_model"], ep.cfg["bgm_prompt"])
        if getattr(a, "force", False) and a.cmd == "bgm" or not fresh(src, key):
            ep.need_external("Lyria の BGM 生成")
            raw = bd / "bgm_raw"
            raw.write_bytes(
                gemini_audio({"model": ep.cfg["bgm_model"], "input": ep.cfg["bgm_prompt"]}, "Lyria")
            )  # 既定の MP3 で受け取る
            run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-ar", "48000", "-ac", "2", src])
            raw.unlink()
            mark(src, key)
            print(f"BGM 生成: {dur_of(src):.1f}s")
    else:
        f = ep.root / kind
        if not f.exists():
            die(f"bgm のファイルがない: {f}")
        key = sha("file", f.stat().st_size, f.stat().st_mtime)
        if not fresh(src, key):
            run(["ffmpeg", "-v", "error", "-y", "-i", f, "-ar", "48000", "-ac", "2", src])
            mark(src, key)
    d = dur_of(src)
    n = max(1, math.ceil((need + 10) / max(d - 4, 1)))
    lkey = sha(Path(str(src) + ".key").read_text(encoding="utf-8"), n)
    if not fresh(long, lkey):
        if n == 1:
            shutil.copy(src, long)
        else:  # つなぎ目をクロスフェードして必要な長さまで伸ばす
            ins = functools.reduce(operator.iadd, (["-i", src] for _ in range(n)), [])
            fc, prev = [], "[0:a]"
            for i in range(1, n):
                fc.append(f"{prev}[{i}:a]acrossfade=d=4:c1=tri:c2=tri[x{i}]")
                prev = f"[x{i}]"
            run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    *ins,
                    "-filter_complex",
                    ";".join(fc),
                    "-map",
                    prev,
                    long,
                ]
            )
        mark(long, lkey)
    return long
