#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["opencv-python-headless>=4.10", "numpy"]
# ///
"""録画の区間から、顔の位置と場面の切り替わりを取る。縦型ショート(view: face)で digest.py short が呼ぶ。

usage: uv run faces.py <録画> <開始秒> <終了秒> <毎秒のコマ数> <出力する json>

出力: {"cuts": [秒, ...], "faces": [[秒, [[x, y, 幅, 高さ], ...]], ...]}
時刻は録画の先頭からの秒、座標は録画のピクセル。顔は大きい順。毎秒 2 コマと、場面が替わった直後のコマを調べる。
毎秒のコマ数は、作る動画と同じにする。違うと、切り替わりの時刻が動画のコマとずれる。
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import IO, cast

import cv2
import numpy as np

MODEL = Path(__file__).resolve().parent.parent / "assets/faces/yunet-2023mar.onnx"
WIDTH = 960  # 調べるときの横幅。これより小さくすると、引きの画面の顔を落とす
# 場面の切り替わりとみなす、色の分布の違いと画素の違いの下限。同じ部屋でカメラが替わると 0.22〜0.37 と 69 以上、フェードは画素が 10 以下
CUT, JOLT = 0.2, 15
STAY = (
    4  # 前後のこのコマ数と比べても違うときだけ、切り替わりとみなす。カメラの閃光は数コマで元に戻る
)
SURE = 0.6  # 顔の確からしさの下限


def histogram(image):
    h = cv2.calcHist([image], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3)
    return cv2.normalize(h, None, 1, 0, cv2.NORM_L1)


def differ(a, b):
    return cv2.compareHist(a[0], b[0], cv2.HISTCMP_BHATTACHARYYA) > CUT


def is_cut(looks, i):
    """i 番目のコマで場面が替わったか。looks はコマごとの (色の分布, 縮めた画像)"""
    before, now = looks[i - 1], looks[i]
    return (
        differ(before, now)
        and np.abs(now[1].astype(int) - before[1]).mean() > JOLT
        and differ(before, looks[min(i + STAY, len(looks) - 1)])
        and differ(looks[max(i - 1 - STAY, 0)], now)
    )


def scan(video, start, end, fps):
    size = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries"]
        + ["stream=width,height", "-of", "csv=p=0", video],
        text=True,
    )
    full = int(size.split(",")[0]), int(size.split(",")[1])
    w, h = WIDTH, round(WIDTH * full[1] / full[0] / 2) * 2
    scale = full[0] / w
    finder = cv2.FaceDetectorYN.create(str(MODEL), "", (w, h), SURE)
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-threads", "2", "-ss", str(start), "-t", str(end - start)]
        + ["-i", video, "-an", "-vf", f"fps={fps},scale={w}:{h}"]
        + ["-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        stdout=subprocess.PIPE,
    )
    pipe = cast(IO[bytes], proc.stdout)
    looks, faces = [], []
    while len(raw := pipe.read(w * h * 3)) == w * h * 3:
        image = np.frombuffer(raw, np.uint8).reshape(h, w, 3)
        small = cv2.resize(image, (160, 90))
        looks.append((histogram(small), small))
        n = len(looks) - 1
        if n % (fps // 2) == 0 or differ(looks[n - 1], looks[n]):
            _, found = finder.detect(image)
            boxes = [
                [round(float(x) * scale) for x in f[:4]] for f in (() if found is None else found)
            ]
            faces.append([round(start + n / fps, 3), sorted(boxes, key=lambda b: -b[2] * b[3])])
    if proc.wait():
        sys.exit("ffmpeg が録画を読めなかった")
    cuts = [round(start + i / fps, 3) for i in range(1, len(looks)) if is_cut(looks, i)]
    return {"cuts": cuts, "faces": faces}


if __name__ == "__main__":
    video, start, end, fps, out = sys.argv[1:]
    cv2.setNumThreads(2)
    # 誤りだけ。モデルを読むたびに出る、結果に関わらない警告を隠す
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    found = scan(video, float(start), float(end), int(fps))
    Path(out).write_text(json.dumps(found), encoding="utf-8")
