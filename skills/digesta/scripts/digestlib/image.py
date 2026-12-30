"""グラレコ画像"""

import re

from .browser import browser, new_page
from .common import die, run
from .prepare import sync_lib


def cmd_image(ep, a):
    ep.need_digest()
    src = ep.grareco_src
    if not src.exists():
        die(
            f"digest/grareco.html(または grareco.{ep.cfg['style']}.html)がない。digest/lib/grareco-base.html をコピーして書く"
        )
    sync_lib(ep, with_episode=False)
    ep.out.mkdir(exist_ok=True)
    p, b, pg = browser()
    pg.goto(src.as_uri())
    pg.wait_for_function("window.READY === true", timeout=30000)
    w, h = pg.evaluate(
        "[document.body.offsetWidth, document.body.offsetHeight]"
    )  # body に指定した設計サイズ
    pg.close()
    for size, px in (("4k", 3840), ("1920", 1920)):
        pg = new_page(
            b, w, h, px / w
        )  # 設計サイズと同じビューポートで開き直す(レイアウトがビューポート基準のため)
        if size == "4k":
            pg.on("console", lambda m: print("  console:", m.text))
        pg.goto(src.as_uri())
        pg.wait_for_function("window.READY === true", timeout=30000)
        if size == "4k":
            sw, sh = pg.evaluate(
                "[document.documentElement.scrollWidth, document.documentElement.scrollHeight]"
            )
            if sw > w or sh > h:
                print(
                    f"注意: 内容がはみ出している(本体 {w}x{h} に対して {sw}x{sh})。文字量かサイズを調整する"
                )
        pg.screenshot(path=str(ep.image(size)))
        pg.close()
        print("出力:", ep.image(size))
    if getattr(a, "split", False):
        split_panels(ep, b, src, w, h)
    b.close()
    p.stop()


def split_panels(ep, b, src, w, h):
    """章ごとのパネルを 16:9 の画像に切り出す。パネルの要素(.panel か main > section)を白地の 16:9 枠の中央に収める"""
    pg = new_page(b, w, h, 2)
    pg.goto(src.as_uri())
    pg.wait_for_function("window.READY === true", timeout=30000)
    rects = pg.evaluate(
        """() => [...document.querySelectorAll('main > section, .panel')].filter((e, i, a) => a.indexOf(e) === i).map(e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })"""
    )
    m = re.match(
        r"rgba?\((\d+),\s*(\d+),\s*(\d+)",
        pg.evaluate("getComputedStyle(document.body).backgroundColor") or "",
    )
    bg = "0x" + "".join(f"{int(v):02x}" for v in m.groups()) if m else "white"
    out = []
    pg.evaluate("""() => { window.__panels = [...document.querySelectorAll('main > section, .panel')].filter((e, i, a) => a.indexOf(e) === i);
      window.__others = [...document.querySelectorAll('header, footer, body > *:not(main)')]; }""")
    for i, (x, y, pw, ph) in enumerate(rects, 1):
        pg.evaluate(
            f"""() => {{ window.__panels.forEach((e, k) => e.style.visibility = k === {i - 1} ? 'visible' : 'hidden'); window.__others.forEach(e => e.style.visibility = 'hidden'); }}"""
        )
        # パネルを含む 16:9 の矩形(余白付き)。ページからはみ出す分は画像側で白く埋める
        pad = 24
        cw, chh = pw + pad * 2, ph + pad * 2
        if cw / chh < 16 / 9:
            cw = chh * 16 / 9
        else:
            chh = cw * 9 / 16
        cx, cy = x + pw / 2 - cw / 2, y + ph / 2 - chh / 2
        tmp = ep.work / f"panel_{i}.png"
        pg.screenshot(
            path=str(tmp),
            clip={
                "x": max(0, cx),
                "y": max(0, cy),
                "width": min(cw, w - max(0, cx)),
                "height": min(chh, h - max(0, cy)),
            },
        )
        dst = ep.out / f"{ep.name}_{ep.NAMES['image']}_{ep.NAMES['chapter']}{i}.png"
        run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-i",
                tmp,
                "-vf",
                f"pad={int(cw * 2)}:{int(chh * 2)}:(ow-iw)/2:(oh-ih)/2:color={bg},scale=1920:1080",
                dst,
            ]
        )
        tmp.unlink()
        out.append(dst)
    pg.evaluate(
        "() => { window.__panels.concat(window.__others).forEach(e => e.style.visibility = ''); }"
    )
    pg.close()
    print(f"分割: {len(out)} 枚 → " + ", ".join(p.name for p in out))
