"""話している人に画面を寄せる(follow)ための、いつ誰を映すかのリスト"""

from itertools import pairwise

from .captions import captions
from .common import crop_fits

Turn = tuple[float, float, str]  # 始まり、終わり、話者。録画の秒で、clip を隙間なく覆う

ALL = "all"  # 引きの画面を表す話者
AUTO = "speakers"  # follow にこう書くと、字幕の話者名から作る
# by_captions の決まり(秒)
JOIN = 1.5  # 発言の間がこれ以内なら、前の人のままにする
HOLD = 2.0  # これに満たない区間(相づち、短い重なり、短い沈黙)では切り替えない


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


def by_captions(rows, start, end, known) -> list[Turn]:
    """字幕の発言 [(始まり, 終わり, 話者, 文), ...] から作る。known は領域を書いた話者"""
    spans = [(max(a, start), min(b, end), who) for a, b, who, _ in rows]
    spans = [x for x in spans if x[0] < x[1]]
    edges = sorted({start, end, *(t for a, b, _ in spans for t in (a, b))})
    turns, who = [], ALL
    for a, b in pairwise(edges):
        talking = {x for lo, hi, x in spans if lo <= a and b <= hi}
        if talking:
            who = talking.pop() if len(talking) == 1 else ALL
        elif round(b - a, 3) > JOIN:
            who = ALL
        turns.append((a, b, who if who in known else ALL))
    turns = merged(turns)
    # 短い区間から順にまとめる。前から順だと、相づちで細切れになった長い発言が、丸ごと前の人に含まれてしまう
    while len(turns) > 1:
        k = min(range(len(turns)), key=lambda i: turns[i][1] - turns[i][0])
        a, b, _ = turns[k]
        if round(b - a, 3) >= HOLD:
            break
        turns[k] = (a, b, turns[k - 1 if k else 1][2])
        turns = merged(turns)
    return turns


def clip_turns(ep, clip) -> list[Turn]:
    """clip の follow から作る。follow がなければ空"""
    if "follow" not in clip:
        return []
    start, end = float(clip["start"]), float(clip["end"])
    if clip["follow"] == AUTO:
        return by_captions(captions(ep.root) or [], start, end, ep.cfg["speakers"] or {})
    return by_hand(clip["follow"], start, end)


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


def check_follow(ep, clip):
    """clip の follow の (誤り, 注意)"""
    rows, start, end = clip["follow"], float(clip["start"]), float(clip["end"])
    speakers = ep.cfg["speakers"] or {}
    errs, warns = [], []
    if rows == AUTO:
        named = [x for x in captions(ep.root) or [] if x[2]]
        if not speakers:
            errs.append("follow: speakers には、digesta.md の speakers が要る")
        if not named:
            errs.append(
                "follow: speakers には、話者名の入った字幕(vtt / srt / Teams の docx)が要る"
            )
        heard = dict.fromkeys(who for a, b, who, _ in named if a < end and b > start)
        if unknown := [who for who in heard if who not in speakers]:
            warns.append(
                f"話す {'、'.join(unknown)} が digesta.md の speakers にない。その間は引きの画面になる"
            )
    elif isinstance(rows, list) and rows and all(map(is_mark, rows)):
        unknown = dict.fromkeys(who for _, who in rows if who != ALL and who not in speakers)
        if unknown:
            errs.append(f"follow の {'、'.join(unknown)} が digesta.md の speakers にない")
        if any(b <= a for (a, _), (b, _) in pairwise(rows)):
            errs.append("follow の時刻が、早い順に並んでいない")
        if outside := [f"{at:g}" for at, _ in rows if not start <= at < end]:
            errs.append(f"follow の {'、'.join(outside)} 秒が clip {start:g}-{end:g} の外")
    else:
        errs.append(f"follow は speakers か [[秒, 話者], ...] で書く(いまは {rows!r})")
    if errs:
        return errs, []
    n = len(clip_turns(ep, clip)) - 1
    if n * 10 > (end - start) * 3:
        warns.append(f"画面が {n} 回切り替わる(目安は 10 秒に 3 回まで)。落ち着かなければ減らす")
    return errs, warns
