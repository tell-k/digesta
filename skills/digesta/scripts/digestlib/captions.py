"""字幕ファイルと Teams の文字起こしから、誰がいつ何を言ったかを読む"""

import re


def captions(root):
    """会議フォルダの vtt / srt の発話を [開始秒, 終了秒, 話者, 文] のリストで返す。
    なければ、取り込んだ Teams の docx(digest/work/transcript_*.md)の発話を使う。どちらもなければ None"""
    fs = sorted(p for p in root.iterdir() if p.suffix.lower() in (".vtt", ".srt"))
    if not fs:
        return teams_docx(root)
    out = []
    for f in fs:
        for block in re.split(
            r"\n\s*\n", f.read_text(encoding="utf-8", errors="replace").replace("\r", "")
        ):
            m = re.search(
                r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d+) *--> *(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d+)",
                block,
            )
            if not m:
                continue
            g = m.groups()
            a = int(g[0] or 0) * 3600 + int(g[1]) * 60 + int(g[2]) + float("0." + g[3])
            b = int(g[4] or 0) * 3600 + int(g[5]) * 60 + int(g[6]) + float("0." + g[7])
            body = " ".join(l.strip() for l in block[m.end() :].split("\n")[1:] if l.strip())
            v = re.search(r"<v ([^>]+)>", body)
            text = re.sub(r"</?[^>]+>", "", body).strip()
            who = v.group(1) if v else ""
            if not v and (sp := re.match(r"^([^:：]{1,30})[:：] *(.*)$", text)):
                who, text = sp.groups()
            if text:
                out.append([round(a, 2), round(b, 2), who, text])
    return sorted(out)


def teams_docx(root):
    """Teams の文字起こし docx を pandoc で取り込んだ md(「話者** 1:23」の行のあとに発言が続く)の発話を
    [開始秒, 終了秒, 話者, 文] で返す。docx の時刻は発言の開始だけで秒単位なので、終了は次の発言の開始にする"""
    rows = []
    for f in sorted((root / "digest/work").glob("transcript_*.md")):
        lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        for i, line in enumerate(lines):
            m = re.match(r"^(.+?)\*\* (\d+(?::\d{2}){1,2})\\?$", line.strip())
            if not m:
                continue
            body = []
            for l in lines[i + 1 :]:
                if not l.strip() or "**" in l:
                    break
                body.append(l.strip().rstrip("\\").strip())
            who = re.sub(r"!\[[^\]]*\]\([^)]*\)(\{[^}]*\})?|\*", "", m.group(1)).strip()
            t = 0
            for x in m.group(2).split(":"):
                t = t * 60 + int(x)
            if body:
                rows.append([t, who, " ".join(body)])
    if not rows:
        return None
    rows.sort(key=lambda r: r[0])
    return [
        [float(a), float(rows[i + 1][0] if i + 1 < len(rows) else a + 30), who, text]
        for i, (a, who, text) in enumerate(rows)
    ]
