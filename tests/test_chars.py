import base64
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import yaml
from PIL import Image, ImageDraw

VARIANTS = ("m1", "m2", "m3", "m4", "m5", "m6", "half", "blink")
SPRITES = [f"{m}_{e}" for m in ("m0", *VARIANTS[:6]) for e in ("open", "half", "blink")]


@pytest.fixture
def make_ep(tmp_path, monkeypatch):
    """会議のフォルダ(digest/work つき)を作り、設定を渡して Ep を返す"""

    def make(**settings):
        from digestlib.common import Ep

        monkeypatch.delenv("DIGESTA_STYLES_PATH", raising=False)
        root = tmp_path / "proj" / "mtg"
        (root / "digest" / "work").mkdir(parents=True)
        (root / "digesta.md").write_text(
            "---\n" + yaml.safe_dump({"external_api": "allow", **settings}) + "---\n",
            encoding="utf-8",
        )
        return Ep(root)

    return make


@pytest.fixture
def image_api(monkeypatch):
    """gemini_image の代わり。画像のファイルを書き、(ファイル名, プロンプト, 元の画像の名前) を記録する"""
    from digestlib import chars

    calls = []

    def fake(ep, prompt, dst, src=None):
        calls.append((dst.name, prompt, src and src.name))
        dst.write_bytes(f"jpeg of {dst.name}".encode())

    monkeypatch.setattr(chars, "gemini_image", fake)
    return calls


def person(path, mouth=None):
    """白い背景に人物(青い四角)を描いた JPEG。mouth を渡すと、口の位置をその色で塗る"""
    im = Image.new("RGB", (200, 200), "white")
    dr = ImageDraw.Draw(im)
    dr.rectangle((60, 40, 139, 199), fill=(40, 80, 160))
    if mouth:
        dr.rectangle((80, 96, 111, 127), fill=mouth)
    im.save(path, quality=95)


class TestGeminiImage:
    @pytest.fixture
    def target(self):
        from digestlib.chars import gemini_image

        return gemini_image

    @pytest.fixture
    def post(self, monkeypatch):
        """gemini_post の代わり。渡した応答を返し、送った本文を記録する"""

        def fake(res):
            from digestlib import narration

            bodies = []
            monkeypatch.setattr(
                narration,
                "gemini_post",
                lambda url, body, what, timeout: bodies.append(body) or res,
            )
            return bodies

        return fake

    def test_writes_last_image_edited_from_source(self, target, make_ep, tmp_path, post):
        # arrange
        src, dst = tmp_path / "base.jpg", tmp_path / "m1.jpg"
        src.write_bytes(b"base")
        bodies = post(
            {
                "steps": [
                    {"type": "thought", "content": [{"type": "image", "data": "eA=="}]},
                    {
                        "type": "model_output",
                        "content": [
                            {"type": "text", "text": "x"},
                            {"type": "image", "data": base64.b64encode(b"jpeg").decode()},
                        ],
                    },
                ]
            }
        )

        # act
        target(make_ep(), "open the mouth", dst, src=src)

        # assert
        assert (dst.read_bytes(), bodies[0]["model"], bodies[0]["input"]) == (
            b"jpeg",
            "gemini-3.1-flash-image",
            [
                {
                    "type": "image",
                    "data": base64.b64encode(b"base").decode(),
                    "mime_type": "image/jpeg",
                },
                {"type": "text", "text": "open the mouth"},
            ],
        )

    def test_dies_without_image(self, target, make_ep, tmp_path, post):
        # arrange
        post({"steps": []})

        # act
        with pytest.raises(SystemExit) as e:
            target(make_ep(), "a cat", tmp_path / "a.jpg")

        # assert
        assert str(e.value) == 'エラー: Gemini 画像生成: 画像が返ってこなかった: {"steps": []}'


class TestCharsSpec:
    @pytest.fixture
    def target(self):
        from digestlib.chars import chars_spec

        return chars_spec

    def test_returns_empty_without_file(self, target, make_ep):
        # act
        actual = target(make_ep())

        # assert
        assert actual == {}

    def test_puts_common_style_before_each_prompt(self, target, make_ep):
        # arrange
        ep = make_ep()
        ep.style["char_style"] = "Flat style."
        (ep.digest / "chars.yaml").write_text(
            "- {name: host, prompt: a woman waving}\n- {name: guest, prompt: a man}\n",
            encoding="utf-8",
        )

        # act
        actual = target(ep)

        # assert
        assert actual == {"host": "Flat style. a woman waving", "guest": "Flat style. a man"}


class TestCmdChars:
    @pytest.fixture
    def target(self):
        from digestlib.chars import cmd_chars

        return cmd_chars

    @pytest.fixture
    def ep(self, make_ep):
        """host(もう作ってある)と guest(まだない)を chars.yaml に書いた会議"""
        from digestlib.chars import chars_spec
        from digestlib.common import mark, sha

        ep = make_ep()
        (ep.digest / "chars.yaml").write_text(
            "- {name: host, prompt: a woman}\n- {name: guest, prompt: a man}\n", encoding="utf-8"
        )
        (ep.digest / "chars").mkdir()
        (ep.digest / "chars" / "host.jpg").write_bytes(b"old")
        mark(
            ep.digest / "chars" / "host.jpg",
            sha("char", ep.cfg["image_model"], chars_spec(ep)["host"]),
        )
        return ep

    def test_dies_without_chars_yaml(self, target, make_ep):
        # act
        with pytest.raises(SystemExit) as e:
            target(make_ep(), SimpleNamespace(force=False))

        # assert
        assert str(e.value).startswith("エラー: digest/chars.yaml がない。")

    def test_generates_characters_that_are_not_fresh(self, target, ep, image_api, capsys):
        # act
        target(ep, SimpleNamespace(force=False))

        # assert
        cd = ep.digest / "chars"
        assert {
            "made": [c[0] for c in image_api],
            "host": (cd / "host.jpg").read_bytes(),
            "key": (cd / "guest.jpg.key").exists(),
            "out": capsys.readouterr().out.splitlines()[:2],
        } == {
            "made": ["guest.jpg"],
            "host": b"old",
            "key": True,
            "out": ["生成: guest", f"キャラクター 2 体。今回生成: guest → {cd}"],
        }

    def test_skips_characters_not_named_in_only(self, target, ep, image_api, capsys):
        # act
        target(ep, SimpleNamespace(force=False, only="host"))

        # assert
        assert (image_api, capsys.readouterr().out) == (
            [],
            f"キャラクター 2 体。今回生成: なし → {ep.digest / 'chars'}\n",
        )


class TestCharKey:
    @pytest.fixture
    def target(self):
        from digestlib.chars import char_key

        return char_key

    @pytest.mark.parametrize(
        ("name", "expected"),
        [("host", hashlib.sha256(b"jpeg").hexdigest()[:16]), ("guest", None), (None, None)],
    )
    def test_returns_hash_of_character_image(self, target, make_ep, name, expected):
        # arrange
        ep = make_ep()
        (ep.digest / "chars").mkdir()
        (ep.digest / "chars" / "host.jpg").write_bytes(b"jpeg")

        # act
        actual = target(ep, name)

        # assert
        assert actual == expected


class TestWipeDir:
    @pytest.fixture
    def target(self):
        from digestlib.chars import wipe_dir

        return wipe_dir

    @pytest.mark.parametrize(("wipe", "expected"), [("", None), ("wipe/anchor", "wipe/anchor")])
    def test_returns_folder_under_project(self, target, make_ep, wipe, expected):
        # arrange
        ep = make_ep(wipe=wipe)

        # act
        actual = target(ep)

        # assert
        assert actual == (expected and ep.root.parent / expected)


class TestWipeKey:
    @pytest.fixture
    def target(self):
        from digestlib.chars import wipe_key

        return wipe_key

    @pytest.mark.parametrize(
        ("wipe", "made", "expected"),
        [("", False, None), ("wipe/anchor", False, None), ("wipe/anchor", True, "abc")],
    )
    def test_returns_key_of_sprites(self, target, make_ep, wipe, made, expected):
        # arrange
        ep = make_ep(wipe=wipe)
        if made:
            sd = ep.root.parent / wipe / "sprites"
            sd.mkdir(parents=True)
            (sd / "sprites.key").write_text("abc", encoding="utf-8")

        # act
        actual = target(ep)

        # assert
        assert actual == expected


class TestCmdWipe:
    @pytest.fixture
    def target(self):
        from digestlib.chars import cmd_wipe

        return cmd_wipe

    @pytest.fixture
    def ep(self, make_ep):
        """ワイプのフォルダ(wipe/anchor)を設定した会議"""
        ep = make_ep(wipe="wipe/anchor")
        (ep.root.parent / "wipe" / "anchor").mkdir(parents=True)
        return ep

    @pytest.fixture
    def sprites(self, monkeypatch):
        """wipe_sprites の代わり。渡されたフォルダを記録する"""
        from digestlib import chars

        calls = []
        monkeypatch.setattr(chars, "wipe_sprites", lambda ep, d: calls.append(d))
        return calls

    def test_dies_without_wipe_setting(self, target, make_ep):
        # act
        with pytest.raises(SystemExit) as e:
            target(make_ep(), SimpleNamespace(force=False))

        # assert
        assert str(e.value).startswith("エラー: 設定 wipe が空。")

    def test_dies_without_wipe_yaml(self, target, ep):
        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(force=False))

        # assert
        assert str(e.value).startswith(
            f"エラー: {ep.root.parent / 'wipe' / 'anchor' / 'wipe.yaml'} がない。"
        )

    def test_dies_when_prompt_is_empty(self, target, ep):
        # arrange
        spec = ep.root.parent / "wipe" / "anchor" / "wipe.yaml"
        spec.write_text("prompt: ' '\n", encoding="utf-8")

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, SimpleNamespace(force=False))

        # assert
        assert str(e.value) == f"エラー: {spec} の prompt が空"

    def test_generates_base_and_variants_edited_from_base(
        self, target, ep, image_api, sprites, capsys
    ):
        # arrange
        from digestlib.chars import WIPE_BASE, WIPE_EDIT, WIPE_VARIANTS

        d = ep.root.parent / "wipe" / "anchor"
        (d / "wipe.yaml").write_text("prompt: an anchor woman\n", encoding="utf-8")

        # act
        target(ep, SimpleNamespace(force=False))

        # assert
        assert {
            "calls": image_api,
            "sprites": sprites,
            "out": capsys.readouterr().out.splitlines()[0],
        } == {
            "calls": [
                ("base.jpg", "an anchor woman " + WIPE_BASE, None),
                *[(f"{n}.jpg", WIPE_EDIT + WIPE_VARIANTS[n], "base.jpg") for n in VARIANTS],
            ],
            "sprites": [d],
            "out": f"ワイプのキャラクター: {d}。今回生成: base, {', '.join(VARIANTS)}",
        }

    def test_generates_nothing_when_images_are_fresh(self, target, ep, image_api, sprites, capsys):
        # arrange
        d = ep.root.parent / "wipe" / "anchor"
        (d / "wipe.yaml").write_text("prompt: an anchor woman\n", encoding="utf-8")
        target(ep, SimpleNamespace(force=False))
        capsys.readouterr()

        # act
        target(ep, SimpleNamespace(force=False))

        # assert
        assert (len(image_api), capsys.readouterr().out.splitlines()[0]) == (
            9,
            f"ワイプのキャラクター: {d}。今回生成: なし",
        )


class TestWipePatchMask:
    @pytest.fixture
    def target(self):
        from digestlib.chars import wipe_patch_mask

        return wipe_patch_mask

    def test_returns_none_for_same_images(self, target):
        # arrange
        base = Image.new("RGB", (160, 160), "white")

        # act
        actual = target(base, base.copy())

        # assert
        assert actual is None

    def test_masks_large_difference_and_drops_small_one(self, target):
        # arrange
        base = Image.new("RGB", (160, 160), "white")
        var = base.copy()
        dr = ImageDraw.Draw(var)
        dr.rectangle((48, 48, 95, 95), fill="black")  # 3 × 3 ブロックの差(口)
        dr.rectangle((144, 144, 159, 159), fill="black")  # 1 ブロックだけの差(ゆらぎ)

        # act
        actual = target(base, var)

        # assert
        assert (actual.size, actual.getpixel((72, 72)), actual.getpixel((152, 152))) == (
            (160, 160),
            255,
            0,
        )


class TestWipeSprites:
    @pytest.fixture
    def target(self):
        from digestlib.chars import wipe_sprites

        return wipe_sprites

    @pytest.fixture
    def folder(self, tmp_path):
        """ベースと差分の画像を置いたフォルダ。m1 だけは口が変わっていない(ベースと同じ)"""
        d = tmp_path / "anchor"
        d.mkdir()
        person(d / "base.jpg")
        for n in VARIANTS:
            person(d / f"{n}.jpg", None if n == "m1" else (255, 230, 0))
        return d

    def test_writes_sprites_of_every_mouth_and_eye(self, target, folder, capsys):
        # act
        target(None, folder)

        # assert
        sd = folder / "sprites"
        im = {n: Image.open(sd / f"{n}.png") for n in ("m0_open", "m1_open", "m3_open", "m0_blink")}
        px = {n: i.tobytes() for n, i in im.items()}
        assert {
            "files": sorted(f.name for f in sd.glob("*.png")),
            "sheet": Image.open(sd / "sheet.png").size,
            "sprite": (im["m0_open"].mode, im["m0_open"].size),
            "alpha": (im["m0_open"].getpixel((0, 0))[3], im["m0_open"].getpixel((44, 60))[3]),
            "mouth": (px["m3_open"] != px["m0_open"], px["m1_open"] != px["m0_open"]),
            "eyes": px["m0_blink"] != px["m0_open"],
            "key": len((sd / "sprites.key").read_text()),
            "note": capsys.readouterr().out.split("。")[0],
        } == {
            "files": sorted([*(f"{n}.png" for n in SPRITES), "sheet.png"]),
            "sheet": (1400, 600),
            "sprite": ("RGBA", (88, 88)),
            "alpha": (0, 255),
            "mouth": (True, False),
            "eyes": True,
            "key": 20,
            "note": "注意: 差分 m1 がベースと同じ(口や目が変わっていない)",
        }

    def test_keeps_sprites_of_same_images(self, target, folder):
        # arrange
        target(None, folder)
        (folder / "sprites/m0_open.png").unlink()

        # act
        target(None, folder)

        # assert
        assert not (folder / "sprites/m0_open.png").exists()

    def test_dies_when_background_is_not_separated(self, target, tmp_path):
        # arrange
        for n in ("base", *VARIANTS):
            Image.new("RGB", (64, 64), "white").save(tmp_path / f"{n}.jpg")

        # act
        with pytest.raises(SystemExit) as e:
            target(None, tmp_path)

        # assert
        assert str(e.value).startswith("エラー: ワイプのキャラクター画像から人物を切り出せない")


class TestWipeTrack:
    FPS = 10

    @pytest.fixture
    def target(self):
        from digestlib.chars import wipe_track

        return wipe_track

    @pytest.fixture
    def ep(self, tmp_path):
        (tmp_path / "narr").mkdir()
        return SimpleNamespace(work=tmp_path, has_intro=True)

    @pytest.fixture
    def voice(self, monkeypatch):
        """ffmpeg の代わり。フレームごとの音量(0〜1)から、16kHz・16bit の音声を標準出力に返す"""

        def fake(amps):
            from digestlib import chars

            x = np.repeat(np.array(amps, dtype=np.float32), 16000 // self.FPS)
            raw = (x * 32767).astype(np.int16).tobytes()
            monkeypatch.setattr(
                chars.subprocess,
                "run",
                lambda cmd, capture_output, check: SimpleNamespace(stdout=raw),
            )

        return fake

    def test_moves_mouth_by_volume_and_shows_only_while_talking(self, target, ep, voice):
        # arrange
        segs = [
            ("c_opening", 12, True, True, (1780, 945)),
            ("t1", 30, True, False, (1780, 945)),
            ("clip", 8, False, False, (1780, 945)),
            ("c_outro", 1, True, True, (300, 945)),
        ]
        voice([1.0] * 22 + [0.3] * 5 + [0.1] * 5 + [1.0] * 5 + [0.0] * 14)

        # act
        actual = target(ep, Path("voice.wav"), segs, self.FPS, {})

        # assert
        blink = next(i for i, r in enumerate(actual) if r[1] != "open")
        breath = [1.6 * math.sin(2 * math.pi * (i / self.FPS) / 4.3) for i in range(51)]
        assert {
            "frames": len(actual),
            "mouth": "".join(r[0][1] for r in actual[:42]),
            "eyes": [r[1] for r in actual[blink : blink + 4]],
            "hidden": [round(r[5], 2) for r in actual[:9] + actual[42:50]],
            "shown": [round(r[5], 2) for r in actual[11:40]],
            "fade": [round(r[5], 2) for r in actual[9:11] + actual[40:42]],
            "name": [i for i, r in enumerate(actual) if r[6]],
            "nod": round(max(r[3] - b for r, b in zip(actual[38:42], breath[38:42])), 1),
        } == {
            "frames": 51,
            "mouth": "0" + "3" * 22 + "2222" + "1111" + "3" * 7 + "2100",
            "eyes": ["half", "blink", "blink", "half"],
            "hidden": [0.0] * 17,
            "shown": [1.0] * 29,
            "fade": [0.33, 0.67, 0.69, 0.21],
            "name": list(range(12)),
            "nod": 4.2,
        }

    def test_moves_mouth_by_vowels_of_narration(self, target, ep, voice):
        # arrange
        morae = [[0.0, 0.25, "a", False], [0.25, 0.55, "i", True], [0.95, 1.2, "N", False]]
        (ep.work / "narr" / "opening.vis.json").write_text(json.dumps({"morae": morae}))
        voice([1.0] * 20)

        # act
        actual = target(
            ep,
            Path("voice.wav"),
            [("c_opening", 20, True, True, (1780, 945))],
            self.FPS,
            {"c_opening": ("opening", 0.2)},
        )

        # assert
        assert (
            "".join(r[0][1] for r in actual) == "03" + "333" + "0555" + "333" + "111" + "3333" + "2"
        )


class TestWipePositions:
    @pytest.fixture
    def target(self):
        from digestlib.chars import wipe_positions

        return wipe_positions

    @pytest.mark.parametrize(
        ("cards", "expected"),
        [
            ("100,200", {"default": (100, 200)}),
            ({"opening": "300, 400"}, {"opening": (300, 400)}),
        ],
    )
    def test_returns_centers_of_main_and_cards(self, target, make_ep, cards, expected):
        # arrange
        ep = make_ep(wipe_pos_card=cards)

        # act
        actual = target(ep)

        # assert
        assert actual == ((1780, 945), expected)


class TestWipeFootCss:
    @pytest.fixture
    def target(self):
        from digestlib.chars import wipe_foot_css

        return wipe_foot_css

    @pytest.mark.parametrize(
        ("settings", "csubs", "expected"),
        [
            ({}, False, ""),
            ({"wipe": "wipe/anchor", "wipe_pos_card": "1780,500"}, False, ""),
            ({"wipe": "wipe/anchor"}, False, ".foot { right: 289px !important; }"),
            (
                {
                    "wipe": "wipe/anchor",
                    "wipe_pos_card": {"opening": "1780,945"},
                    "card_subs_overlay": False,
                },
                True,
                ".foot { right: 196px !important; }",
            ),
        ],
    )
    def test_widens_right_margin_of_footer_under_wipe(
        self, target, make_ep, settings, csubs, expected
    ):
        # arrange
        ep = make_ep(**settings)

        # act
        actual = target(ep, "opening", csubs)

        # assert
        assert actual == expected


class TestRenderWipe:
    SIZE = (72, 112)  # 窓 40px + 余白 16px × 2、高さは名札の分を足す
    PLATE = (0x22, 0x26, 0x2B, 255)

    @pytest.fixture
    def target(self):
        from digestlib.chars import render_wipe

        return render_wipe

    @pytest.fixture
    def make(self, make_ep, tmp_path, monkeypatch):
        """ワイプの差分画像と声を置いた会議を作る。フォントは空のフォルダから探す"""

        def fake(**settings):
            from digestlib import chars

            ep = make_ep(
                wipe="wipe/anchor",
                wipe_size=40,
                fps=10,
                wipe_pos_card={"default": "1780,945", "opening": "300,900"},
                **settings,
            )
            sd = ep.root.parent / "wipe" / "anchor" / "sprites"
            sd.mkdir(parents=True)
            for n in SPRITES:
                Image.new("RGBA", (30, 30), (40, 80, 160, 255)).save(sd / f"{n}.png")
            (sd / "sprites.key").write_text("abc", encoding="utf-8")
            (ep.work / "narr").mkdir()
            (ep.work / "narr" / "opening.vis.json").write_text("{}", encoding="utf-8")
            (ep.work / "voice.wav").write_bytes(b"RIFF")
            monkeypatch.setattr(chars, "FONT_CACHE", tmp_path / "fonts")
            return ep

        return fake

    @pytest.fixture
    def track(self, monkeypatch):
        """wipe_track の代わり。3 フレーム(消えている、名札つきで出ている、半分の濃さ)を返し、渡された区切りを記録する"""
        from digestlib import chars

        calls = []

        def fake(ep, voice, segs, fps, narr_of):
            calls.append(segs)
            return [
                ["m0", "open", 0.0, 0.0, 0.0, 0.0, True],
                ["m3", "blink", 1.0, -2.0, 1.5, 1.0, True],
                ["m0", "open", 0.0, 0.0, 0.0, 0.5, False],
            ]

        monkeypatch.setattr(chars, "wipe_track", fake)
        return calls

    @pytest.fixture
    def popen(self, monkeypatch):
        """ffmpeg(Popen)の代わり。出力のファイルを書き、標準入力に来たフレームを記録する"""

        def fake(code=0):
            from digestlib import chars

            procs = []

            class Proc:
                def __init__(self, cmd, stdin):
                    self.cmd, self.frames, self.stdin = cmd, [], self
                    Path(cmd[-1]).write_bytes(b"mov")
                    procs.append(self)

                def write(self, data):
                    self.frames.append(data)

                def close(self):
                    pass

                def wait(self):
                    return code

            monkeypatch.setattr(chars.subprocess, "Popen", Proc)
            return procs

        return fake

    SEGS = (("c_opening", 1, True, True), ("t1", 2, True, False))

    def test_writes_frames_with_window_and_name_plate(self, target, make, track, popen):
        # arrange
        ep, procs = make(wipe_name="Anna"), popen()
        out = ep.work / "wipe.mov"

        # act
        actual = target(ep, ep.work / "voice.wav", list(self.SEGS), out, {})

        # assert
        w, h = self.SIZE
        frames = [np.frombuffer(f, np.uint8).reshape(h, w, 4) for f in procs[0].frames]
        assert {
            "result": actual,
            "segs": track[0],
            "size": procs[0].cmd[procs[0].cmd.index("-s") + 1],
            "alpha": [int(f[..., 3].max()) for f in frames],
            "plate": [tuple(int(v) for v in f[46, 36]) == self.PLATE for f in frames],
            "key": Path(str(out) + ".key").exists(),
        } == {
            "result": (
                out,
                "1744+(-1480)*between(t,0.000,0.100)",
                "909+(-45)*between(t,0.000,0.100)",
            ),
            "segs": [
                ("c_opening", 1, True, True, (300, 900)),
                ("t1", 2, True, False, (1780, 945)),
            ],
            "size": "72x112",
            "alpha": [0, 255, 127],
            "plate": [False, True, False],
            "key": True,
        }

    def test_returns_fresh_video_without_rendering(self, target, make, track, popen):
        # arrange
        ep, procs = make(), popen()
        out = ep.work / "wipe.mov"
        first = target(ep, ep.work / "voice.wav", list(self.SEGS), out, {})

        # act
        actual = target(ep, ep.work / "voice.wav", list(self.SEGS), out, {})

        # assert
        assert (actual, len(procs)) == (first, 1)

    def test_dies_when_ffmpeg_fails(self, target, make, track, popen):
        # arrange
        ep = make()
        popen(code=1)

        # act
        with pytest.raises(SystemExit) as e:
            target(ep, ep.work / "voice.wav", list(self.SEGS), ep.work / "wipe.mov", {})

        # assert
        assert str(e.value) == "エラー: ワイプの映像を書き出せなかった"
