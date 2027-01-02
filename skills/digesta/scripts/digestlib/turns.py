"""話している人に画面を寄せる(follow)ための、いつ誰を映すかのリスト"""

from itertools import pairwise

from .common import crop_fits

Turn = tuple[float, float, str]  # 始まり、終わり、話者。録画の秒で、clip を隙間なく覆う

ALL = "all"  # 引きの画面を表す話者


def merged(rows) -> list[Turn]:
    """同じ話者が続く所を 1 つにまとめる"""
    out: list[Turn] = []
    for start, end, who in rows:
        if out and out[-1][2] == who:
            start = out.pop()[0]
        out.append((start, end, who))
    return out


def by_hand(rows, start, end) -> list[Turn]:
    """手で書いた [[秒, 話者], ...] から作る。最初の時刻より前は引きの画面"""
    marks = [(start, ALL), *((float(at), who) for at, who in rows), (end, ALL)]
    return merged((a, b, who) for (a, who), (b, _) in pairwise(marks) if a < b)


def clip_turns(clip) -> list[Turn]:
    """clip の follow から作る。follow がなければ空"""
    if "follow" not in clip:
        return []
    return by_hand(clip["follow"], float(clip["start"]), float(clip["end"]))


def check_speakers(speakers, size):
    """設定 speakers の誤り。size は録画の大きさ"""
    if not isinstance(speakers, dict):
        return [f"speakers は 名前: 幅:高さ:左:上 の組で書く(いまは {speakers!r})"]
    errs = [
        f"speakers の {who} は録画({size[0]}x{size[1]})の中の 幅:高さ:左:上 で書く(いまは {crop!r})"
        for who, crop in speakers.items()
        if not crop_fits(crop, size)
    ]
    if ALL in speakers:
        errs.append(f"speakers に {ALL} は書けない(引きの画面の名前。領域は crop で決める)")
    return errs


def is_mark(x):
    """手で書く follow の 1 つ分 [秒, 話者] の形か"""
    return (
        isinstance(x, list) and len(x) == 2 and type(x[0]) in (int, float) and isinstance(x[1], str)
    )


def check_follow(clip, speakers):
    """clip の follow の (誤り, 注意)"""
    rows, start, end = clip["follow"], float(clip["start"]), float(clip["end"])
    if not isinstance(rows, list) or not rows or not all(map(is_mark, rows)):
        return [f"follow は [[秒, 話者], ...] で書く(いまは {rows!r})"], []
    errs = []
    unknown = dict.fromkeys(who for _, who in rows if who != ALL and who not in speakers)
    if unknown:
        errs.append(f"follow の {'、'.join(unknown)} が digesta.md の speakers にない")
    if any(b <= a for (a, _), (b, _) in pairwise(rows)):
        errs.append("follow の時刻が、早い順に並んでいない")
    if outside := [f"{at:g}" for at, _ in rows if not start <= at < end]:
        errs.append(f"follow の {'、'.join(outside)} 秒が clip {start:g}-{end:g} の外")
    if errs:
        return errs, []
    n = len(clip_turns(clip)) - 1
    if n * 10 > (end - start) * 3:
        return [], [f"画面が {n} 回切り替わる(目安は 10 秒に 3 回まで)。落ち着かなければ減らす"]
    return [], []
