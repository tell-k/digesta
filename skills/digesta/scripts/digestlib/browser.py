"""ブラウザと、記事の画面・図(録画がない回のスライド素材)"""

import hashlib
import ipaddress
import math
import re
import socket
import urllib.parse
from pathlib import Path

from .common import die


def browser(w=1920, h=1080, scale=1, **kw):
    from playwright.sync_api import sync_playwright

    p = sync_playwright().start()
    try:
        b = p.chromium.launch()
    except Exception:  # noqa: BLE001 Playwright の失敗は種類を問わず代わりを探す
        # Playwright の版に合う Chromium が未取得のとき、キャッシュ済みの headless shell で代用する
        cands = sorted(
            Path.home().glob(
                "Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"
            )
        ) + sorted(
            Path.home().glob(
                ".cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"
            )
        )
        if not cands:
            die(
                "Chromium がない。次を実行する: uv run --with playwright playwright install chromium-headless-shell"
            )
        b = p.chromium.launch(executable_path=str(cands[-1]))
    return p, b, new_page(b, w, h, scale, **kw)


def new_page(b, w=1920, h=1080, scale=1, **kw):
    pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=scale, **kw)
    pg.on("pageerror", lambda e: print("pageerror:", e))
    return pg


# ---------- 記事の画面と図(録画がない回のスライド素材) ----------
def web_url(u):
    if not re.match(r"https?://", u or ""):
        die(f"URL は http(s):// で始まるものだけ: {u!r}")
    return u


_HOST_OK = {}


def public_host(host):
    """host が公開アドレスだけに名前解決されるか。プライベート・ループバック・リンクローカルなどを 1 つでも含むか、名前解決できなければ False"""
    if host not in _HOST_OK:
        try:
            ips = {
                ipaddress.ip_address(x[4][0].split("%")[0])  # pyright: ignore[reportAttributeAccessIssue] アドレスは str
                for x in socket.getaddrinfo(host, None)
            }
        except (OSError, UnicodeError, ValueError):
            ips = set()
        ips = {getattr(ip, "ipv4_mapped", None) or ip for ip in ips}
        _HOST_OK[host] = bool(ips) and all(ip.is_global and not ip.is_multicast for ip in ips)
    return _HOST_OK[host]


def canon_url(u):
    """URL を、判定する Python と接続する Playwright(WHATWG の URL)とで読み方がずれない形に組み立て直す。ずれうる URL は None。
    \\ ・制御文字・空白・非 ASCII を含むもの、ホスト部分に @(ユーザー情報)や % があるもの、
    WHATWG が IPv4 として読むが Python では読めない数字のホスト(0x7f.1 / 2130706433 / 0127.0.0.1 など)は止める"""
    if not u or any(c == "\\" or ord(c) <= 0x20 or ord(c) >= 0x7F for c in u):
        return None
    try:
        s = urllib.parse.urlsplit(u)
        host, port = s.hostname, s.port
    except ValueError:
        return None
    if s.scheme not in ("http", "https") or "@" in s.netloc or "%" in s.netloc:
        return None
    if not host:
        return None
    if ":" in host:
        try:
            host = f"[{ipaddress.IPv6Address(host).compressed}]"
        except ValueError:
            return None
    else:
        labels = host.split(".")
        if labels[-1] == "" and len(labels) > 1:
            labels = labels[:-1]
        if re.fullmatch(
            r"0x[0-9a-f]*|[0-9]+", labels[-1]
        ):  # WHATWG は最後のラベルが数字なら IPv4 として読む
            try:
                host = str(ipaddress.IPv4Address(".".join(labels)))
            except ValueError:
                return None
    return urllib.parse.urlunsplit(
        (s.scheme, host + (f":{port}" if port is not None else ""), s.path, s.query, "")
    )


def guard_web(pg, url):
    """記事のページから、内部向けのアドレス(プライベート・ループバック・リンクローカルなど)へのリクエストを止める。利用者が指定した記事のホストだけは許す。
    Playwright の route はリダイレクト先では呼ばれないので、リダイレクトは route の中で 1 段ずつ追い、行き先ごとに確かめる。WebSocket は止める。
    URL は canon_url で組み立て直し、確かめた URL そのものを取りに行く(Python と Playwright で URL の読み方がずれてすり抜けないように)。
    route はページではなくコンテキストにかける(ページの JS が開いたポップアップも同じコンテキストに入る)。
    記事の URL のリダイレクトは先に解決し、最後の URL を返す(開く URL と実際の URL をそろえ、記事の相対パスがずれないようにする)"""
    allow = urllib.parse.urlsplit(canon_url(url) or "").hostname

    def follow(fetch, u):
        for _ in range(10):
            c = canon_url(u)
            host = c and urllib.parse.urlsplit(c).hostname
            if not host or not (host == allow or public_host(host)):
                print(f"止めた(内部向けのアドレス、または読み方がずれうる URL): {u}")
                return None, u
            u = c
            r = fetch(u)
            loc = r.headers.get("location")
            if not (300 <= r.status < 400 and loc):
                return r, u
            u = urllib.parse.urljoin(u, loc)  # pyright: ignore[reportArgumentType] u は上で None でないと確かめてある
        return None, u

    def handle(route):
        u = route.request.url
        if not u.startswith(("http://", "https://")):
            return route.continue_()  # data: / blob: はネットワークに出ない
        try:
            r, _ = follow(lambda x: route.fetch(url=x, max_redirects=0), u)
        except Exception:  # noqa: BLE001 取得の失敗は種類を問わず通信を止める
            return route.abort()
        return route.fulfill(response=r) if r else route.abort("blockedbyclient")

    r, final = follow(lambda x: pg.request.get(x, max_redirects=0, timeout=60000), url)
    if r is None:
        die(f"記事の URL が内部向けのアドレスへリダイレクトされる: {final}")
    pg.context.route("**/*", handle)
    # WebSocket は connect_to_server() を呼ばなければサーバーにつながらない(close() は sync で戻らないことがあるので呼ばない)
    pg.context.route_web_socket("**/*", lambda ws: None)
    return final


def media_name(name):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name or ""):
        die(f"名前は英数字と _ - だけ: {name!r}")
    return name


def cmd_shot(ep, a):
    """記事のページを開き、最初の画面(1280x800、2 倍の解像度)を digest/media/<名前>.png に撮る。スライドの kind: shot に使う"""
    if len(a.args) != 2:
        die("usage: digest.py shot <会議> <名前> <URL>")
    name, url = media_name(a.args[0]), web_url(a.args[1])
    md = ep.digest / "media"
    md.mkdir(parents=True, exist_ok=True)
    p, b, pg = browser(
        1280, 800, 2, service_workers="block"
    )  # Service Worker からのリクエストは route を通らない
    try:
        pg.goto(guard_web(pg, url), wait_until="load", timeout=60000)  # pyright: ignore[reportArgumentType] 開けない URL なら guard_web が止める
        pg.wait_for_timeout(2500)
        # 大きなバナーで題名が画面の外にあることがある。記事の h1 が上の方に来るようにスクロールする
        pg.evaluate("""() => { const t = (document.querySelector('meta[property="og:title"]') || {}).content || document.title;
          const hs = [...document.querySelectorAll('h1, h2')].filter((x) => x.textContent.trim().length > 4);
          const h = hs.find((x) => t.includes(x.textContent.trim().slice(0, 12))) || document.querySelector('article h1, main h1, h1');
          if (h) window.scrollTo(0, Math.max(0, h.getBoundingClientRect().top + window.scrollY - 140)); }""")
        pg.wait_for_timeout(800)
        dst = md / f"{name}.png"
        pg.screenshot(path=str(dst))
        print(f"撮影: {dst.relative_to(ep.digest)}(題名: {pg.title()})")
    finally:
        b.close()
        p.stop()


def cmd_figures(ep, a):
    """記事の本文の画像(幅 300px 以上)と og:image を digest/media/<名前>_NN.<拡張子> に取り出し、番号つきの一覧画像 <名前>_sheet.jpg を作る。
    gif(動く画像)はそのまま、動く webp / png は gif にする。取れない画像(svg など)は、ページ上の見た目を撮る"""
    import io

    from PIL import Image, ImageDraw

    if len(a.args) != 2:
        die("usage: digest.py figures <会議> <名前> <URL>")
    name, url = media_name(a.args[0]), web_url(a.args[1])
    md = ep.digest / "media"
    md.mkdir(parents=True, exist_ok=True)
    p, b, pg = browser(
        1280, 900, 1, service_workers="block"
    )  # Service Worker からのリクエストは route を通らない
    got = []
    # 画像は取り直さず、ブラウザが読み込んだレスポンスの中身を使う(ページが指す任意の URL へ、こちらから別にリクエストを出さない)。
    # リダイレクトされた画像は、元の URL でも引けるようにする
    loaded = {}

    def on_response(r):
        if r.request.resource_type == "image" and r.ok:
            q = r.request
            while q:
                loaded.setdefault(q.url, r)
                q = q.redirected_from

    pg.on("response", on_response)
    try:
        pg.goto(guard_web(pg, url), wait_until="load", timeout=60000)  # pyright: ignore[reportArgumentType] 開けない URL なら guard_web が止める
        pg.evaluate(
            "async () => { for (let y = 0; y < document.body.scrollHeight; y += 600) { window.scrollTo(0, y); await new Promise((r) => setTimeout(r, 150)); } window.scrollTo(0, 0); }"
        )
        pg.wait_for_timeout(1500)
        found = pg.evaluate("""async () => {
          const root = document.querySelector('article') || document.querySelector('main') || document.body;
          const all = [...root.querySelectorAll('img')];
          const m = document.querySelector('meta[property="og:image"]');
          let og = '';
          if (m && m.content) {  // og:image はページが読み込まないので、ページの中で読み込ませる
            try { og = new URL(m.content, location.href).href; } catch (e) {}
            if (og) await new Promise((r) => { const im = new Image(); im.onload = im.onerror = r; im.src = og; setTimeout(r, 15000); });
          }
          const list = all.map((im, i) => ({ i, src: im.currentSrc || im.src, alt: im.alt || '', w: im.naturalWidth, h: im.naturalHeight }))
            .filter((x) => x.w >= 300 && x.h >= 150);
          return { og, list };
        }""")
        pg.wait_for_timeout(300)
        items = (
            [{"i": -1, "src": found["og"], "alt": "og:image", "w": 0, "h": 0}]
            if found["og"]
            else []
        ) + found["list"]
        seen = set()
        for x in items:
            src = x["src"]
            if not src or src in seen or not re.match(r"https?://", src):
                continue
            seen.add(src)
            n = "og" if x["i"] < 0 else f"{len([g for g in got if g[0] != 'og']) + 1:02d}"
            data = None
            if src in loaded:
                try:
                    data = loaded[src].body()
                except Exception:  # noqa: BLE001, S110 取れなければページ上の見た目を撮る
                    pass
            dst = None
            if data:
                try:
                    im = Image.open(io.BytesIO(data))
                    if im.format == "GIF":
                        dst = md / f"{name}_{n}.gif"
                        dst.write_bytes(data)
                    elif getattr(im, "is_animated", False):
                        dst = md / f"{name}_{n}.gif"
                        im.save(dst, save_all=True, loop=0)
                    else:
                        dst = md / f"{name}_{n}.png"
                        im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(dst)
                except Exception:  # noqa: BLE001 取れない画像は種類を問わず飛ばす
                    dst = None
            if dst is None and x["i"] >= 0:  # 取れない画像は、ページ上の見た目を撮る
                try:
                    root = (
                        pg.locator("article").first
                        if pg.locator("article").count()
                        else (
                            pg.locator("main").first
                            if pg.locator("main").count()
                            else pg.locator("body")
                        )
                    )
                    dst = md / f"{name}_{n}.png"
                    root.locator("img").nth(x["i"]).screenshot(path=str(dst))
                except Exception:  # noqa: BLE001 取れない画像は種類を問わず飛ばす
                    dst = None
            if dst:
                got.append((n, dst, x["alt"]))
    finally:
        b.close()
        p.stop()
    if not got:
        print("画像なし")
        return
    tw, th, cols = 400, 260, 3
    rows_ = math.ceil(len(got) / cols)
    sheet = Image.new("RGB", (cols * tw, rows_ * (th + 30)), "white")
    dr = ImageDraw.Draw(sheet)
    for k, (n, f, alt) in enumerate(got):
        im = Image.open(f)
        im.seek(0)
        im = im.convert("RGB")
        im.thumbnail((tw - 10, th - 10))
        x0, y0 = (k % cols) * tw, (k // cols) * (th + 30)
        sheet.paste(im, (x0 + 5, y0 + 5))
        dr.text(
            (x0 + 8, y0 + th + 4),
            f"{n}  {Image.open(f).size[0]}x{Image.open(f).size[1]}",
            fill="black",
        )
    sheet.save(md / f"{name}_sheet.jpg", quality=85)
    for n, f, alt in got:
        im = Image.open(f)
        print(
            f"{f.relative_to(ep.digest)}  {im.size[0]}x{im.size[1]}{'  (動く)' if getattr(im, 'is_animated', False) else ''}  alt: {alt[:60]}"
        )
    print(f"一覧: {(md / f'{name}_sheet.jpg').relative_to(ep.digest)}")


def media_hash(ep, rel):
    f = ep.digest / str(rel)
    return hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else "missing"


def html_files(ep, src):
    files = src.parent.iterdir() if src.parent == ep.digest else src.parent.rglob("*")
    return sorted(
        (str(f.relative_to(src.parent)), f.stat().st_size, f.stat().st_mtime)
        for f in files
        if f.is_file() and f != src
    )


def capture_html(ep, browser, url, fd, d, clock=False, alpha=False, still=False):
    pg = new_page(browser, *(ep.size if ep.full else (1344, 756)), service_workers="block")
    blocked = []

    def local(route):
        if route.request.url.startswith("file:"):
            return route.continue_()
        blocked.append(route.request.url)
        route.abort()

    pg.context.route("**/*", local)
    pg.context.route_web_socket("**/*", lambda ws: (blocked.append(ws.url), ws.close()))
    try:
        if clock:
            pg.clock.install(time=0)
            pg.clock.pause_at(1000)
        pg.goto(url)
        capture_seq(ep, pg, fd, d, clock=clock, alpha=alpha, still=still)
    finally:
        pg.close()
        if blocked:
            die("HTML の外部通信を遮断: " + ", ".join(blocked))


def keep_alpha(png):
    """Chrome は全面が不透明なコマを透明度なしの PNG で保存する。連番の途中で形式が変わると
    ffmpeg がフィルタを組み直し、重ねた絵の時刻がずれて消えるので、RGBA にそろえる"""
    with open(png, "rb") as f:
        color_type = f.read(26)[25]  # IHDR の color type(6 が RGBA)
    if color_type != 6:
        from PIL import Image

        with Image.open(png) as im:
            im.convert("RGBA").save(png)


def capture_seq(ep, pg, fd, d, check=False, clock=False, alpha=False, still=False):
    """開いたページの CSS アニメーション(document.getAnimations())を時刻指定で1フレームずつ fd に撮る。
    check なら、撮る前に最後の時刻へ進め、図解の崩れ(diagram.js の dgCheck)を一覧で返す。
    still なら最後の 1 コマだけを撮る(絵コンテ用)"""
    pg.evaluate("""async () => {
      await document.fonts.ready;
      await Promise.all([...document.images].map((im) => im.complete ? 0 : new Promise((r) => (im.onload = im.onerror = r))));
    }""")
    if clock:
        pg.evaluate("""() => {
          window.__ready = false;
          Promise.resolve(window.PREPARE?.()).then(() => window.__ready = true);
        }""")
        for _ in range(313):
            if pg.evaluate("window.__ready"):
                break
            pg.clock.run_for(16)
        else:
            die("PREPARE が5秒以内に完了しません")
    else:
        pg.evaluate("async () => { if (window.PREPARE) await window.PREPARE(); }")
    seek = pg.evaluate("typeof window.SEEK === 'function'")
    if seek and clock:
        pg.clock.resume()
        clock = False
    end = pg.evaluate(
        """manual => {
      const anims = document.getAnimations();
      anims.forEach((a) => a.pause());
      window.__seek = (ms) => anims.forEach((a) => (a.currentTime = ms));
      if (manual) return window.DURATION ?? -1;
      const t = anims.map((a) => a.effect.getComputedTiming().endTime);
      return t.some((x) => !isFinite(x)) ? -1 : Math.max(0, ...t);
    }""",
        seek or clock,
    )
    rec = d if end < 0 else min(d, end / 1000 + 0.2)
    issues = []
    if check:
        pg.evaluate(f"window.__seek({rec * 1000:.0f})")
        issues = pg.evaluate("window.dgCheck ? dgCheck() : []")
    n = max(1, math.ceil(rec * ep.fps))
    prev = 0
    for i in [n - 1] if still else range(n):
        ms = i * 1000 / ep.fps
        if clock and i:
            pg.clock.run_for(round(ms) - prev)
        prev = round(ms)
        pg.evaluate("ms => window.__seek(ms)", ms)
        if seek:
            pg.evaluate("async ms => { await window.SEEK(ms); }", ms)
            pg.evaluate(
                "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
            )
        if alpha:
            png = fd / f"{i:05d}.png"
            pg.screenshot(path=str(png), type="png", omit_background=True)
            keep_alpha(png)
        else:
            pg.screenshot(path=str(fd / f"{i:05d}.jpg"), type="jpeg", quality=95)
    return issues
