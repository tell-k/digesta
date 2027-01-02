"""語の時刻(asr.py windows --asr の結果)を、字幕の文に割り当てる"""

import difflib
import json
import re
import unicodedata

Word = tuple[float, float, str]  # 始まり、終わり、語
Chunk = tuple[str, float, float]  # 文字のかたまり、始まり、終わり

NEAR = 0.3  # 字幕の前後で、この秒数までの語を使う
ENOUGH = 0.8  # 一致した文字がこの割合に届かない字幕(要約した文など)には割り当てない
SAME = 0.5  # 別の区間で起こした同じ言葉とみなす、始まりの差(秒)
BREAKS = ("\n", "\\N", "\\n")


def windows(work) -> list[list[Word]]:
    """work/win/*.json の語を、1 ファイル 1 リストで返す。区間どうしは時刻が重なりうるので混ぜない"""
    return [
        [(a, b, w) for s in json.loads(f.read_text(encoding="utf-8")) for a, b, w in s["words"]]
        for f in sorted((work / "win").glob("*.json"))
    ]


def letters(text):
    """突き合わせに使う文字。1 文字ずつ NFKC にし(㈱ は「株」、㍻ は「平」「成」になる)、大文字と小文字をそろえ、記号と空白を除く"""
    return [c for x in text for c in unicodedata.normalize("NFKC", x).casefold() if c.isalnum()]


def collate(text, words, start, end):
    """字幕の文を、読む文字 1 つずつのかたまりに切り、語と突き合わせる。(一致した文字の割合, かたまり, それぞれの時刻) を返す。
    時刻は (語の番号, 始まり, 終わり) で、付かなければ None。記号と改行は前のかたまりに、行の頭の記号は次のかたまりに付ける"""
    cells, own, head = [], [], ""
    for x in re.findall(r"\\[Nnh]|.", text, re.DOTALL):
        cs = letters(x) if len(x) == 1 else []
        if cs:
            own += [(c, len(cells)) for c in cs]
            cells.append(head + x)
            head = ""
        elif cells and not head and not cells[-1].endswith(BREAKS):
            cells[-1] += x
        else:
            head += x
    if head and cells:
        cells[-1] += head
    heard = [
        (c, k, a + (b - a) * i / len(cs), a + (b - a) * (i + 1) / len(cs))
        for k, (a, b, w) in enumerate(words)
        if a < end + NEAR and b > start - NEAR
        for cs in [letters(w)]
        for i, c in enumerate(cs)
    ]
    blocks = difflib.SequenceMatcher(
        None, [x[0] for x in own], [x[0] for x in heard], autojunk=False
    ).get_matching_blocks()
    times: list[tuple[int, float, float] | None] = [None] * len(cells)
    for i, j, n in blocks:
        for (_, cell), (_, k, a, b) in zip(own[i : i + n], heard[j : j + n], strict=True):
            k, a, _ = times[cell] or (k, a, b)
            times[cell] = (k, a, b)
    return sum(x.size for x in blocks) / max(1, len(own)), cells, times


def align(text, words, start, end, enough=ENOUGH) -> list[Chunk] | None:
    """字幕の文を [(文字のかたまり, 始まり, 終わり)] にする。時刻は元の録画の秒。つなぐと元の文に戻る。
    一致した文字が足りないとき、ASS の指定({...})を含むときは None"""
    rate, cells, times = collate(text, words, start, end)
    if rate < enough or re.search("[{}]", text):
        return None
    ends = [*times, (0, end, end)]
    chunks: list[Chunk] = []
    last, at = None, start
    for i, (cell, hit) in enumerate(zip(cells, times, strict=True)):
        if hit:
            word, a, b = hit
        else:
            # 時刻が付かない文字は、次に時刻が付く文字(なければ字幕の終わり)までの間を等分する。間が 0.01 秒(ASS の刻み)もなければ前のかたまりに付ける
            left, until = next((n, x[1]) for n, x in enumerate(ends[i:]) if x)
            room = until - at > 0.01
            word, a, b = (None, at, at + (until - at) / left) if room else (last, at, at)
        a = max(a, at)
        at = max(a, b)
        if chunks and word == last and not chunks[-1][0].endswith(BREAKS):
            chunks[-1] = (chunks[-1][0] + cell, chunks[-1][1], at)
        else:
            chunks.append((cell, a, at))
        last = word
    return chunks


def align_best(text, wins, start, end, enough=ENOUGH) -> list[Chunk] | None:
    """区間ごとの語(windows の結果)のうち、一致の割合が最も高い区間を使って割り当てる"""
    words = max(wins, key=lambda ws: collate(text, ws, start, end)[0], default=[])
    return align(text, words, start, end, enough)


def spoken(phrase, wins, clips) -> list[float]:
    """clips の中で phrase を言い始める時刻。同じ所が複数の区間にあれば 1 つにまとめる"""
    want = "".join(letters(phrase))
    found: list[float] = []
    for words in wins if want else []:
        heard = [(c, a) for a, _, w in words for c in letters(w)]
        text = "".join(c for c, _ in heard)
        found += [heard[m.start()][1] for m in re.finditer(f"(?={re.escape(want)})", text)]
    hits: list[float] = []
    for at in sorted(found):
        inside = any(float(c["start"]) <= at < float(c["end"]) for c in clips)
        if inside and (not hits or at - hits[-1] > SAME):
            hits.append(at)
    return hits
