#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6", "playwright>=1.48", "pillow>=10", "numpy>=1.26", "fonttools>=4.47", "python-pptx>=1.0"]
# ///
"""会議の録画と文字起こしから、議事録・グラレコ画像・ダイジェスト動画を作るビルドツール。

usage: uv run digest.py <command> <会議のディレクトリ> [options]

  init       digest/ のひな形を作り、音声抽出と文字起こしの取り込みをする
  minutes    digest/minutes.md を output/ に出す                     [--format md|docx|both]
  sheet      元動画のコンタクトシート(全体像の把握用)を作る          [--step 秒]
  grid       指定秒のフレームにグリッドを重ねて出す(クロップ座標の特定用)  秒 ...
  crop       指定秒のフレームから画面共有の領域を自動で検出し、crop の値を出す    秒 ...
  frames     完成動画の確認用に、区切りごとのフレームを 1 枚の一覧にする         [--all]
  plan       episode.yaml / cuts.yaml / narration.md を検査し、ビルド前に尺の見積もりを出す
  storyboard 音声を作らずに全スライドの完成形を描き、1 枚に並べる(ナレーションの合成とビルドの前の確認用)
  deck       digest/deck.yaml から、配って読む資料(編集できる pptx と PDF)を output/ に作る
  image      digest/grareco.html を描画して output/ に PNG を出す           [--split]
             --split で、章ごとのパネル(.panel / .col)も 16:9 の画像(<名前>_graphic_chN.png。file_names: ja なら _グラレコ_章N.png)に切り出す(Slack にスレッドで貼る用)
  narration  digest/narration.md から音声を合成する                  [--only 名前,名前] [--force]
  bgm        BGM を生成する                                          [--force]
  video      動画を作る(変わった部分だけ作り直す)                      [--force] [--no-bgm]
  voices     声のサンプルを作る                                      声の名前 ...
  chars      digest/chars.yaml のキャラクター画像を Gemini で生成する     [--only 名前,名前] [--force]
  wipe       設定 wipe のキャラクター(右下のワイプでナレーションを喋る)の画像を Gemini で作り、口と目の差分を組み立てる  [--force]
  status     設定と、各成果物が最新かどうかを表示する
  shot       記事のページの最初の画面を digest/media/<名前>.png に撮る(スライドの kind: shot 用)    名前 URL
  figures    記事の本文の画像と og:image を digest/media/<名前>_NN.* に取り出し、一覧 <名前>_sheet.jpg を作る    名前 URL

人が編集するのは digest/ 直下のテキスト(minutes.md / narration.md / cuts.yaml / episode.yaml / deck.yaml / grareco.html / icons.js)と、
設定・ルール・人名と用語の用語集を書く digesta.md(プロジェクト直下と会議フォルダ。会議のほうが優先)。
digest/lib と digest/work は自動生成なので編集しない。
"""

import argparse
import sys
from pathlib import Path

from digestlib.bgm import cmd_bgm
from digestlib.browser import cmd_figures, cmd_shot
from digestlib.chars import cmd_chars, cmd_wipe
from digestlib.check import cmd_frames, cmd_plan
from digestlib.common import Ep
from digestlib.deck import cmd_deck
from digestlib.image import cmd_image
from digestlib.narration import ENV_DIRS, cmd_narration, cmd_voices
from digestlib.prepare import cmd_crop, cmd_grid, cmd_init, cmd_minutes, cmd_sheet
from digestlib.story import cmd_storyboard
from digestlib.video import cmd_status, cmd_video


def main():
    for f in (
        sys.stdout,
        sys.stderr,
    ):  # Windows のパイプ出力は既定が cp932 で、日本語の一部の文字で落ちる。UTF-8 にそろえる
        f.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "cmd",
        choices=[
            "init",
            "minutes",
            "sheet",
            "grid",
            "crop",
            "frames",
            "plan",
            "storyboard",
            "deck",
            "image",
            "narration",
            "bgm",
            "video",
            "voices",
            "chars",
            "wipe",
            "status",
            "shot",
            "figures",
        ],
    )
    ap.add_argument("dir")
    ap.add_argument("args", nargs="*")
    ap.add_argument("--force", action="store_true", help="キャッシュを無視して作り直す")
    ap.add_argument("--only", help="narration / chars: 作り直す名前(カンマ区切り)")
    ap.add_argument("--no-bgm", action="store_true", help="video: BGM を入れない")
    ap.add_argument(
        "--split", action="store_true", help="image: 章ごとのパネルも 16:9 の画像に切り出す"
    )
    ap.add_argument("--step", type=int, default=150, help="sheet: フレーム間隔(秒)")
    ap.add_argument("--all", action="store_true", help="frames: 本編カットの最後のフレームも抜く")
    ap.add_argument(
        "--format",
        choices=["md", "docx", "both"],
        help="minutes: 出力形式(省略時は設定の minutes_format)",
    )
    ap.add_argument(
        "--minutes",
        type=float,
        help="plan: 目標の長さ(分)。見積もりとの差と、足す・削る字数の目安を出す",
    )
    a = ap.parse_args()
    ep = Ep(a.dir)
    ENV_DIRS[:] = [ep.root, ep.root.parent, Path.cwd()]
    {
        "init": cmd_init,
        "minutes": cmd_minutes,
        "sheet": cmd_sheet,
        "grid": cmd_grid,
        "crop": cmd_crop,
        "frames": cmd_frames,
        "plan": cmd_plan,
        "storyboard": cmd_storyboard,
        "deck": cmd_deck,
        "image": cmd_image,
        "narration": cmd_narration,
        "bgm": cmd_bgm,
        "video": cmd_video,
        "voices": cmd_voices,
        "chars": cmd_chars,
        "wipe": cmd_wipe,
        "status": cmd_status,
        "shot": cmd_shot,
        "figures": cmd_figures,
    }[a.cmd](ep, a)


if __name__ == "__main__":
    main()
