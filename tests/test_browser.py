import io
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image


def image_bytes(fmt, frames=1):
    """320x200 の画像の中身。frames が 2 なら動く画像"""
    ims = [Image.new("RGB", (320, 200), c) for c in ("red", "blue")[:frames]]
    buf = io.BytesIO()
    ims[0].save(buf, fmt, save_all=frames > 1, append_images=ims[1:])
    return buf.getvalue()


def response(status=200, location=None):
    return SimpleNamespace(status=status, headers={"location": location} if location else {})


def image_response(url, data, kind="image", ok=True, via=None):
    """ブラウザが読み込んだレスポンス。via はリダイレクトされる前の URL"""
    before = SimpleNamespace(url=via, redirected_from=None) if via else None

    def body():
        if data is None:
            raise RuntimeError("body is gone")
        return data

    request = SimpleNamespace(resource_type=kind, url=url, redirected_from=before)
    return SimpleNamespace(request=request, ok=ok, body=body)


class FakeRoute:
    """Playwright の Route の代わり。どう片づけたかを done に残す"""

    def __init__(self, url, fetched=None):
        self.request = SimpleNamespace(url=url)
        self.fetched = fetched
        self.done = None

    def continue_(self):
        self.done = ("continue",)

    def abort(self, *reason):
        self.done = ("abort", *reason)

    def fulfill(self, response):
        self.done = ("fulfill", response.status)

    def fetch(self, url, max_redirects):
        if self.fetched is None:
            raise RuntimeError("fetch failed")
        return self.fetched


class FakeContext:
    def __init__(self):
        self.routes = {}
        self.sockets = {}

    def route(self, pattern, handler):
        self.routes[pattern] = handler

    def route_web_socket(self, pattern, handler):
        self.sockets[pattern] = handler


class FakeClock:
    def __init__(self, calls):
        self.calls = calls

    def install(self, time):
        self.calls.append(("install", time))

    def pause_at(self, t):
        self.calls.append(("pause_at", t))

    def run_for(self, ms):
        self.calls.append(("run_for", ms))

    def resume(self):
        self.calls.append(("resume",))


class FakeLocator:
    def __init__(self, page, count=1, index=None):
        self.page = page
        self.size = count
        self.index = index
        self.first = self

    def count(self):
        return self.size

    def locator(self, selector):
        return self

    def nth(self, index):
        return FakeLocator(self.page, index=index)

    def screenshot(self, path):
        if self.index in self.page.broken:
            raise RuntimeError("element is not visible")
        Image.new("RGB", (320, 200), "green").save(path)


class FakePage:
    """Playwright の Page の代わり。
    answer は evaluate の答えを返す関数、on_goto は goto のときに起こすこと(レスポンスやリクエスト)"""

    def __init__(self, answer=lambda script, *args: None, on_goto=lambda pg: None, gets=None):
        self.answer = answer
        self.on_goto = on_goto
        self.calls = []
        self.shots = []
        self.handlers = {}
        self.broken = set()
        self.closed = False
        self.context = FakeContext()
        self.clock = FakeClock(self.calls)
        self.request = SimpleNamespace(
            get=lambda url, max_redirects, timeout: (gets or {}).get(url, response())
        )

    def on(self, event, handler):
        self.handlers[event] = handler

    def goto(self, url, **kw):
        self.calls.append(("goto", url))
        self.on_goto(self)

    def wait_for_timeout(self, ms):
        pass

    def evaluate(self, script, *args):
        self.calls.append(("evaluate", script, *args))
        return self.answer(script, *args)

    def screenshot(self, path, **kw):
        Image.new("RGB", (4, 4), "white").save(path)
        self.shots.append(Path(path).name)

    def title(self):
        return "記事の題名"

    def locator(self, selector):
        return FakeLocator(self, count=1 if selector == "main" else 0)

    def close(self):
        self.closed = True


class FakeBrowser:
    def __init__(self, page=None):
        self.page = page or FakePage()
        self.opened = []
        self.closed = False

    def new_page(self, **kw):
        self.opened.append(kw)
        return self.page

    def close(self):
        self.closed = True


class FakePlaywright:
    """sync_playwright().start() が返すものの代わり。fail 回だけ launch に失敗する"""

    def __init__(self, fail=0):
        self.fail = fail
        self.launched = []
        self.stopped = False
        self.chromium = self
        self.browser = FakeBrowser()

    def launch(self, **kw):
        self.launched.append(kw)
        if len(self.launched) <= self.fail:
            raise RuntimeError("Executable doesn't exist")
        return self.browser

    def stop(self):
        self.stopped = True


@pytest.fixture
def mod():
    from digestlib import browser

    return browser


@pytest.fixture
def playwright(monkeypatch, tmp_path):
    """sync_playwright を差し替え、ホームを tmp_path に向ける"""

    def fake(fail=0):
        p = FakePlaywright(fail)
        monkeypatch.setattr(
            "playwright.sync_api.sync_playwright", lambda: SimpleNamespace(start=lambda: p)
        )
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
        return p

    return fake


@pytest.fixture
def ep(tmp_path):
    """会議の代わり(digest のフォルダだけを持つ)"""
    (tmp_path / "digest").mkdir()
    return SimpleNamespace(digest=tmp_path / "digest", fps=10, full=False, size=(1080, 1920))


@pytest.fixture
def opened(monkeypatch, mod):
    """browser() と guard_web() を差し替え、渡したページを開いたことにする"""

    def fake(page):
        p = FakePlaywright()
        p.browser.page = page
        monkeypatch.setattr(mod, "browser", lambda *a, **kw: (p, p.browser, page))
        monkeypatch.setattr(mod, "guard_web", lambda pg, url: url)
        return p

    return fake


class TestBrowser:
    @pytest.fixture
    def target(self):
        from digestlib.browser import browser

        return browser

    def test_opens_page_of_given_size(self, target, playwright):
        # arrange
        p = playwright()

        # act
        actual = target(800, 600, 2, service_workers="block")

        # assert
        expected = (
            p,
            p.browser,
            [
                {
                    "viewport": {"width": 800, "height": 600},
                    "device_scale_factor": 2,
                    "service_workers": "block",
                }
            ],
        )
        assert expected == (actual[0], actual[1], p.browser.opened)

    def test_falls_back_to_cached_headless_shell(self, target, playwright, tmp_path):
        # arrange
        p = playwright(fail=1)
        shell = (
            tmp_path / "Library/Caches/ms-playwright/chromium_headless_shell-1"
            "/chrome-headless-shell-mac/chrome-headless-shell"
        )
        shell.parent.mkdir(parents=True)
        shell.write_bytes(b"")

        # act
        target()

        # assert
        assert p.launched == [{}, {"executable_path": str(shell)}]

    def test_dies_without_chromium(self, target, playwright):
        # arrange
        playwright(fail=1)

        # act
        with pytest.raises(SystemExit) as e:
            target()

        # assert
        assert "Chromium がない" in str(e.value)


class TestNewPage:
    @pytest.fixture
    def target(self):
        from digestlib.browser import new_page

        return new_page

    def test_prints_page_error(self, target, capsys):
        # arrange
        pg = target(FakeBrowser())

        # act
        pg.handlers["pageerror"]("boom")

        # assert
        assert capsys.readouterr().out == "pageerror: boom\n"


class TestWebUrl:
    @pytest.fixture
    def target(self):
        from digestlib.browser import web_url

        return web_url

    def test_returns_http_url(self, target):
        # act
        actual = target("https://example.com/a")

        # assert
        assert actual == "https://example.com/a"

    @pytest.mark.parametrize("url", ["file:///etc/passwd", None])
    def test_dies_on_other_scheme(self, target, url):
        # act
        with pytest.raises(SystemExit) as e:
            target(url)

        # assert
        assert "http(s)://" in str(e.value)


class TestPublicHost:
    @pytest.fixture
    def target(self, monkeypatch, mod):
        monkeypatch.setattr(mod, "_HOST_OK", {})
        return mod.public_host

    @pytest.fixture
    def resolve(self, monkeypatch, mod):
        """名前解決の代わり。呼ばれた回数を返すリストを渡す"""

        def fake(addresses):
            asked = []

            def getaddrinfo(host, port):
                asked.append(host)
                if addresses is None:
                    raise OSError("unknown host")
                return [(None, None, None, "", (x, 0)) for x in addresses]

            monkeypatch.setattr(mod.socket, "getaddrinfo", getaddrinfo)
            return asked

        return fake

    @pytest.mark.parametrize(
        ("addresses", "expected"),
        [
            (["93.184.216.34"], True),
            (["93.184.216.34", "10.0.0.1"], False),
            (["fe80::1%en0"], False),
            (["::ffff:127.0.0.1"], False),
            (None, False),
        ],
    )
    def test_tells_if_all_addresses_are_public(self, target, resolve, addresses, expected):
        # arrange
        resolve(addresses)

        # act
        actual = target("example.com")

        # assert
        assert actual is expected

    def test_resolves_same_host_once(self, target, resolve):
        # arrange
        asked = resolve(["93.184.216.34"])

        # act
        target("example.com")
        target("example.com")

        # assert
        assert asked == ["example.com"]


class TestCanonUrl:
    @pytest.fixture
    def target(self):
        from digestlib.browser import canon_url

        return canon_url

    @pytest.mark.parametrize(
        ("url", "expected"),
        [
            ("https://example.com/a?b=1#c", "https://example.com/a?b=1"),
            ("http://example.com.:8080/", "http://example.com.:8080/"),
            ("http://[0:0:0:0:0:0:0:1]:8080/a", "http://[::1]:8080/a"),
            ("http://127.0.0.1./", "http://127.0.0.1/"),
            ("", None),
            ("http://example.com\\@evil.example/", None),
            ("ftp://example.com/", None),
            ("http://user@example.com/", None),
            ("http://example.com:99999/", None),
            ("http:///path", None),
            ("http://[v1.a:b]/", None),
            ("http://[zz]/", None),
            ("http://0x7f.1/", None),
            ("http://2130706433/", None),
        ],
    )
    def test_rebuilds_url_or_rejects_ambiguous_one(self, target, url, expected):
        # act
        actual = target(url)

        # assert
        assert actual == expected


class TestGuardWeb:
    @pytest.fixture
    def target(self, monkeypatch, mod):
        monkeypatch.setattr(mod, "public_host", lambda host: host == "public.example")
        return mod.guard_web

    def test_returns_url_after_redirect(self, target):
        # arrange
        pg = FakePage(gets={"https://article.example/a": response(302, "/b")})

        # act
        actual = target(pg, "https://article.example/a")

        # assert
        expected = ("https://article.example/b", ["**/*"], None)
        assert expected == (actual, list(pg.context.routes), pg.context.sockets["**/*"](None))

    def test_dies_when_article_redirects_to_internal_address(self, target):
        # arrange
        pg = FakePage(
            gets={"https://article.example/a": response(302, "http://internal.example/x")}
        )

        # act
        with pytest.raises(SystemExit) as e:
            target(pg, "https://article.example/a")

        # assert
        assert str(e.value).endswith("リダイレクトされる: http://internal.example/x")

    def test_dies_when_redirects_never_end(self, target):
        # arrange
        pg = FakePage(gets={"https://article.example/a": response(302, "/a")})

        # act
        with pytest.raises(SystemExit) as e:
            target(pg, "https://article.example/a")

        # assert
        assert str(e.value).endswith("リダイレクトされる: https://article.example/a")

    @pytest.mark.parametrize(
        ("route", "expected"),
        [
            (FakeRoute("data:text/plain,x"), ("continue",)),
            (FakeRoute("https://public.example/a.png", response()), ("fulfill", 200)),
            (FakeRoute("http://internal.example/", response()), ("abort", "blockedbyclient")),
            (FakeRoute("http://0x7f.1/", response()), ("abort", "blockedbyclient")),
            (FakeRoute("https://public.example/a.png"), ("abort",)),
        ],
    )
    def test_filters_requests_from_page(self, target, route, expected):
        # arrange
        pg = FakePage()
        target(pg, "https://article.example/a")

        # act
        pg.context.routes["**/*"](route)

        # assert
        assert route.done == expected


class TestMediaName:
    @pytest.fixture
    def target(self):
        from digestlib.browser import media_name

        return media_name

    def test_returns_safe_name(self, target):
        # act
        actual = target("fig_01-a")

        # assert
        assert actual == "fig_01-a"

    @pytest.mark.parametrize("name", ["../a", None])
    def test_dies_on_unsafe_name(self, target, name):
        # act
        with pytest.raises(SystemExit) as e:
            target(name)

        # assert
        assert "英数字と _ - だけ" in str(e.value)


class TestCmdShot:
    @pytest.fixture
    def target(self):
        from digestlib.browser import cmd_shot

        return cmd_shot

    def test_takes_screenshot_of_article(self, target, ep, opened, capsys):
        # arrange
        pg = FakePage()
        p = opened(pg)

        # act
        target(ep, SimpleNamespace(args=["top", "https://article.example/a"]))

        # assert
        expected = (
            [("goto", "https://article.example/a")],
            True,
            (True, True),
            "撮影: media/top.png(題名: 記事の題名)\n",
        )
        actual = (
            pg.calls[:1],
            (ep.digest / "media/top.png").exists(),
            (p.browser.closed, p.stopped),
            capsys.readouterr().out,
        )
        assert expected == actual

    def test_dies_on_wrong_arguments(self, target, ep):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(args=["top"]))

        # assert
        assert "usage: digest.py shot" in str(e.value)


class TestCmdFigures:
    @pytest.fixture
    def target(self):
        from digestlib.browser import cmd_figures

        return cmd_figures

    @pytest.fixture
    def article(self, opened):
        """記事のページ。found は画像を探す JS の答え、responses は読み込んだレスポンス"""

        def fake(found, responses=()):
            pg = FakePage(
                answer=lambda script, *a: found if "og:image" in script else None,
                on_goto=lambda pg: [pg.handlers["response"](r) for r in responses],
            )
            return pg, opened(pg)

        return fake

    def test_saves_images_and_contact_sheet(self, target, ep, article, capsys):
        # arrange
        site = "https://article.example"
        names = ["a.png", "anim.png", "a.png", "", "inline", "b.svg", "gone.png", "junk.png"]
        found = {
            "og": f"{site}/og.gif",
            "list": [
                {"i": i, "src": f"{site}/{x}" if "." in x else x, "alt": x, "w": 320, "h": 200}
                for i, x in enumerate(names)
            ],
        }
        pg, p = article(
            found,
            [
                image_response("https://cdn.example/og.gif", image_bytes("GIF"), via=found["og"]),
                image_response(f"{site}/a.png", image_bytes("PNG")),
                image_response(f"{site}/anim.png", image_bytes("PNG", frames=2)),
                image_response(f"{site}/gone.png", None),
                image_response(f"{site}/junk.png", b"not an image"),
                image_response(f"{site}/b.svg", b"<svg/>", ok=False),
                image_response(f"{site}/app.js", b"js", kind="script"),
            ],
        )
        pg.broken = {6}

        # act
        target(ep, SimpleNamespace(args=["fig", f"{site}/post"]))

        # assert
        expected = (
            ["fig_01.png", "fig_02.gif", "fig_03.png", "fig_04.png", "fig_og.gif", "fig_sheet.jpg"],
            (True, True),
            (
                "media/fig_og.gif  320x200  alt: og:image\n"
                "media/fig_01.png  320x200  alt: a.png\n"
                "media/fig_02.gif  320x200  (動く)  alt: anim.png\n"
                "media/fig_03.png  320x200  alt: b.svg\n"
                "media/fig_04.png  320x200  alt: junk.png\n"
                "一覧: media/fig_sheet.jpg\n"
            ),
        )
        actual = (
            sorted(f.name for f in (ep.digest / "media").iterdir()),
            (p.browser.closed, p.stopped),
            capsys.readouterr().out,
        )
        assert expected == actual

    @pytest.mark.parametrize("og", ["", "https://article.example/og.png"])
    def test_tells_when_no_image_is_found(self, target, ep, article, capsys, og):
        # arrange
        article({"og": og, "list": []}, [image_response(og, b"not an image")])

        # act
        target(ep, SimpleNamespace(args=["fig", "https://article.example/post"]))

        # assert
        assert capsys.readouterr().out == "画像なし\n"

    def test_dies_on_wrong_arguments(self, target, ep):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(args=[]))

        # assert
        assert "usage: digest.py figures" in str(e.value)


class TestMediaHash:
    @pytest.fixture
    def target(self):
        from digestlib.browser import media_hash

        return media_hash

    def test_returns_sha256_of_file(self, target, ep):
        # arrange
        (ep.digest / "a.png").write_bytes(b"abc")

        # act
        actual = target(ep, "a.png")

        # assert
        assert actual == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"

    def test_returns_missing_for_absent_file(self, target, ep):
        # act
        actual = target(ep, "a.png")

        # assert
        assert actual == "missing"


class TestHtmlFiles:
    @pytest.fixture
    def target(self):
        from digestlib.browser import html_files

        return html_files

    @pytest.mark.parametrize(
        ("folder", "expected"),
        [
            ("", [("b.css", 3)]),  # digest の直下では、下のフォルダを見ない
            ("html", [("b.css", 3), ("img/c.png", 2)]),
        ],
    )
    def test_lists_files_beside_html(self, target, ep, folder, expected):
        # arrange
        base = ep.digest / folder
        (base / "img").mkdir(parents=True)
        (base / "a.html").write_text("<p>")
        (base / "b.css").write_text("p{}")
        (base / "img/c.png").write_bytes(b"\x89P")

        # act
        actual = target(ep, base / "a.html")

        # assert
        assert [(name, size) for name, size, _ in actual] == expected


class TestCaptureHtml:
    @pytest.fixture
    def seq(self, monkeypatch, mod):
        seen = []
        monkeypatch.setattr(
            mod, "capture_seq", lambda ep, pg, fd, d, **kw: seen.append((fd, d, kw))
        )
        return seen

    @pytest.fixture
    def target(self, seq):
        from digestlib.browser import capture_html

        return capture_html

    def test_captures_local_html(self, target, ep, seq, tmp_path):
        # arrange
        route = FakeRoute("file:///lib/a.css")
        pg = FakePage(on_goto=lambda pg: pg.context.routes["**/*"](route))
        browser = FakeBrowser(pg)

        # act
        target(ep, browser, "file:///card.html", tmp_path, 3.0)

        # assert
        expected = (
            {"width": 1344, "height": 756},
            [("goto", "file:///card.html")],
            [(tmp_path, 3.0, {"clock": False, "alpha": False, "still": False})],
            ("continue",),
            True,
        )
        actual = (browser.opened[0]["viewport"], pg.calls, seq, route.done, pg.closed)
        assert expected == actual

    def test_dies_when_html_talks_to_outside(self, target, ep, tmp_path):
        # arrange
        route = FakeRoute("http://tracker.example/")
        ws = SimpleNamespace(url="ws://socket.example/", close=lambda: None)

        def on_goto(pg):
            pg.context.routes["**/*"](route)
            pg.context.sockets["**/*"](ws)

        pg = FakePage(on_goto=on_goto)
        browser = FakeBrowser(pg)
        ep.full = True

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, browser, "file:///card.html", tmp_path, 3.0, clock=True)

        # assert
        expected = (
            "エラー: HTML の外部通信を遮断: http://tracker.example/, ws://socket.example/",
            {"width": 1080, "height": 1920},
            [("install", 0), ("pause_at", 1000)],
            ("abort",),
        )
        actual = (str(e.value), browser.opened[0]["viewport"], pg.calls[:2], route.done)
        assert expected == actual


class TestKeepAlpha:
    @pytest.fixture
    def target(self):
        from digestlib.browser import keep_alpha

        return keep_alpha

    def test_converts_opaque_png_to_rgba(self, target, tmp_path):
        # arrange
        png = tmp_path / "a.png"
        Image.new("RGB", (4, 4), "white").save(png)

        # act
        target(png)

        # assert
        assert Image.open(png).mode == "RGBA"

    def test_leaves_rgba_png_untouched(self, target, tmp_path):
        # arrange
        png = tmp_path / "a.png"
        Image.new("RGBA", (4, 4), "white").save(png)
        before = png.stat().st_mtime_ns

        # act
        target(png)

        # assert
        assert png.stat().st_mtime_ns == before


class TestCaptureSeq:
    @pytest.fixture
    def target(self):
        from digestlib.browser import capture_seq

        return capture_seq

    @pytest.fixture
    def page(self):
        """アニメーションのあるページ。ready は window.__ready の答えの列、seek は SEEK があるか、end は終わりの時刻(ms)"""

        def fake(ready=(), seek=False, end=-1):
            answers = iter(ready)

            def answer(script, *args):
                if script == "window.__ready":
                    return next(answers, False)
                if script.startswith("typeof window.SEEK"):
                    return seek
                if script.startswith("manual =>"):
                    return end
                if "dgCheck" in script:
                    return ["はみ出し"]
                return None

            return FakePage(answer=answer)

        return fake

    def test_captures_every_frame_as_jpeg(self, target, ep, page, tmp_path):
        # arrange
        pg = page()

        # act
        actual = target(ep, pg, tmp_path, 0.25)

        # assert
        assert (actual, pg.shots) == ([], ["00000.jpg", "00001.jpg", "00002.jpg"])

    def test_advances_clock_and_reports_layout_issues(self, target, ep, page, tmp_path):
        # arrange
        pg = page(ready=[False, True], end=150)

        # act
        actual = target(ep, pg, tmp_path, 5, check=True, clock=True, alpha=True)

        # assert
        expected = (
            ["はみ出し"],
            [("run_for", 16), ("run_for", 100), ("run_for", 100), ("run_for", 100)],
            ["RGBA", "RGBA", "RGBA", "RGBA"],
        )
        modes = [Image.open(tmp_path / f).mode for f in pg.shots]
        assert expected == (actual, [c for c in pg.calls if c[0] == "run_for"], modes)

    def test_captures_last_frame_with_manual_seek(self, target, ep, page, tmp_path):
        # arrange
        pg = page(ready=[True], seek=True, end=350)

        # act
        target(ep, pg, tmp_path, 5, clock=True, still=True)

        # assert
        expected = (
            ["00005.jpg"],
            [("resume",)],
            [("evaluate", "async ms => { await window.SEEK(ms); }", 500.0)],
        )
        actual = (
            pg.shots,
            [c for c in pg.calls if c[0] in ("resume", "run_for")],
            [c for c in pg.calls if "SEEK(ms)" in str(c[1:2])],
        )
        assert expected == actual

    def test_dies_when_prepare_never_finishes(self, target, ep, page, tmp_path):
        # arrange
        pg = page()

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, pg, tmp_path, 5, clock=True)

        # assert
        assert (str(e.value), len(pg.calls) - 2) == ("エラー: PREPARE が5秒以内に完了しません", 626)
