"""Create the KPB2 v4 interactive test book (V9 B3 in-page actions, C++ and CI).

NON-CHILD CONTENT: synthetic test tones, rich procedural PGM illustrations. Test use only.

  python -m tools.make_interactive_test_book --output build/interactive-test

Pages (content_id 905):
  1: action = "shake"     (grey + reveal_audio: lush apple tree -> red apples shaken onto grass)
  2: action = "face_down" (grey, no reveal_audio: TuanTuan covers eyes peekaboo -> opens paws + stars)
  3: action = "dial_turn" (mono + reveal_audio + post-reveal like question: star music box -> notes spin out)
  4: plain ending page    (no action: TuanTuan & bunny wave goodbye)
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import tempfile

from tools import kpb2, tuantuan_series
from tools.make_reader_test_book import NOT_CHILD, _tone
from tools.story_pack import make_pack

BOOK_ID = "interactive_test"
CONTENT_ID = 905


def _save_art_pgm(art: tuantuan_series.Art, target: Path) -> None:
    kpb2.write_pgm(target, art.w, art.h, art.image.tobytes())


def _draw_music_box(art: tuantuan_series.Art, x: int, y: int, s: float, *, opened: bool) -> None:
    d = art.d
    # Ornate wooden music box base (crisp high-contrast strokes for mono & grey)
    d.rounded_rectangle((x - s * 1.15, y, x + s * 1.15, y + s * 0.92),
                        radius=16, fill=255, outline=0, width=6)
    d.rounded_rectangle((x - s * 0.96, y + s * 0.16, x + s * 0.96, y + s * 0.76),
                        radius=10, fill=255, outline=0, width=4)
    # Winding key / dial on the right side
    d.line((x + s * 1.15, y + s * 0.45, x + s * 1.52, y + s * 0.45), fill=0, width=6)
    for dy in (-0.18, 0.18):
        d.ellipse((x + s * 1.46, y + s * (0.45 + dy) - s * 0.17,
                   x + s * 1.80, y + s * (0.45 + dy) + s * 0.17),
                  fill=255, outline=0, width=5)
    art.star(x, y + s * 0.46, s * 0.30, outline=0, width=4)

    if not opened:
        # Closed lid resting neatly on top with sleeping star emblem
        d.rounded_rectangle((x - s * 1.20, y - s * 0.24, x + s * 1.20, y + s * 0.04),
                            radius=10, fill=255, outline=0, width=6)
        d.arc((x - s * 0.44, y - s * 0.64, x + s * 0.44, y - s * 0.14), 180, 360, fill=0, width=5)
    else:
        # Tilted open lid + spinning star figurine & floating musical notes!
        d.polygon([
            (x - s * 1.15, y),
            (x - s * 1.48, y - s * 0.98),
            (x + s * 0.42, y - s * 1.22),
            (x + s * 0.82, y - s * 0.18),
        ], fill=255, outline=0, width=6)
        d.line((x, y, x, y - s * 0.56), fill=0, width=5)
        art.star(x, y - s * 0.82, s * 0.54, outline=0, width=5)
        # Motion spin arcs around the star
        d.arc((x - s * 0.82, y - s * 1.04, x + s * 0.82, y - s * 0.56), 200, 340, fill=0, width=5)
        d.arc((x - s * 0.82, y - s * 1.04, x + s * 0.82, y - s * 0.56), 20, 160, fill=0, width=5)
        art.music_note(x - s * 1.56, y - s * 0.42, s * 0.52)
        art.music_note(x + s * 1.38, y - s * 0.68, s * 0.56)
        art.music_note(x + s * 2.08, y - s * 0.18, s * 0.48)
        for sx, sy in ((-0.92, -1.32), (0.98, -1.26), (1.85, -1.05)):
            art.star(x + s * sx, y + s * sy, s * 0.25, outline=0, width=4)


def _write_pages(root: Path) -> None:
    # Page 1 (shake, grey): lush apple tree in fenced garden -> ripe apples shaken onto grass!
    p1_before = tuantuan_series.Art()
    p1_before.background("garden")
    p1_before.sun(122, 92, 42)
    p1_before.cloud(302, 84, 48)
    # Big leafy orchard tree (+22% larger) with 4 plump apples high in the canopy
    d1 = p1_before.d
    d1.polygon([(520, 214), (588, 214), (610, 404), (498, 404)], fill=85, outline=0, width=6)
    for dx, dy, rx, ry in ((-94, -28, 102, 80), (94, -24, 102, 80), (0, -86, 132, 96)):
        d1.ellipse((554 + dx - rx, 198 + dy - ry, 554 + dx + rx, 198 + dy + ry),
                   fill=170, outline=0, width=6)
    for ax, ay in ((476, 168), (556, 120), (632, 172), (548, 206)):
        p1_before.apple(ax, ay, 36)
    p1_before.tuantuan(218, 210, 100, "curious", 1, "point")
    p1_before.draw_parent_caption(
        "树上有红苹果，轻轻摇一摇。",
        book_id=BOOK_ID,
        book_title="互动绘本",
        page_number=1,
        page_total=4,
        action="shake",
        revealed=False,
    )
    _save_art_pgm(p1_before, root / "page1.pgm")

    p1_after = tuantuan_series.Art()
    p1_after.background("garden")
    p1_after.sun(122, 92, 42)
    p1_after.cloud(302, 84, 48)
    d1a = p1_after.d
    d1a.polygon([(520, 214), (588, 214), (610, 404), (498, 404)], fill=85, outline=0, width=6)
    for dx, dy, rx, ry in ((-94, -28, 102, 80), (94, -24, 102, 80), (0, -86, 132, 96)):
        d1a.ellipse((554 + dx - rx, 198 + dy - ry, 554 + dx + rx, 198 + dy + ry),
                    fill=170, outline=0, width=6)
    # Rustling leaf arcs & fallen big apples resting safely above y=422!
    for lx, ly in ((454, 250), (654, 258)):
        p1_after.leaf(lx, ly, 28)
    for ax, ay in ((426, 366), (506, 388), (608, 386), (682, 364)):
        d1a.arc((ax - 22, ay - 84, ax + 22, ay - 26), 250, 110, fill=0, width=4)
        p1_after.apple(ax, ay, 38)
    p1_after.tuantuan(218, 210, 100, "happy", 1, "cheer")
    p1_after.draw_parent_caption(
        "树上有红苹果，轻轻摇一摇。",
        book_id=BOOK_ID,
        book_title="互动绘本",
        page_number=1,
        page_total=4,
        action="shake",
        revealed=True,
    )
    _save_art_pgm(p1_after, root / "page1_reveal.pgm")

    # Page 2 (face_down, grey): TuanTuan covers both eyes playing peekaboo -> opens paws under starry moon!
    p2_before = tuantuan_series.Art()
    p2_before.background("room")
    p2_before.window(626, 144, 92)
    p2_before.tuantuan(368, 200, 106, "peekaboo", 0, "cover_eyes")
    p2_before.speech_bubble(184, 134, 58)
    p2_before.draw_parent_caption(
        "团团捂住眼睛躲猫猫，扣下来再翻开看星星。",
        book_id=BOOK_ID,
        book_title="互动绘本",
        page_number=2,
        page_total=4,
        action="face_down",
        revealed=False,
    )
    _save_art_pgm(p2_before, root / "page2.pgm")

    p2_after = tuantuan_series.Art()
    p2_after.background("night")
    p2_after.smiling_moon(614, 126, 84)
    for sx, sy, sr in ((132, 96, 30), (244, 72, 23), (486, 82, 28), (720, 204, 25), (146, 220, 23)):
        p2_after.star(sx, sy, sr, outline=0, width=4)
    p2_after.tuantuan(368, 200, 106, "curious", 1, "cheer")
    p2_after.draw_parent_caption(
        "团团捂住眼睛躲猫猫，扣下来再翻开看星星。",
        book_id=BOOK_ID,
        book_title="互动绘本",
        page_number=2,
        page_total=4,
        action="face_down",
        revealed=True,
    )
    _save_art_pgm(p2_after, root / "page2_reveal.pgm")

    # Page 3 (dial_turn, mono + post-reveal preference question at y=336):
    # Star music box closed -> opens with spinning star & floating music notes!
    p3_q = {
        "prompt": "你最喜欢哪个小动物？",
        "like_topic": "favorite_animal",
        "options": [{"key": "cat", "label": "小猫"}, {"key": "rabbit", "label": "小兔子"}],
    }
    p3_before = tuantuan_series.Art()
    p3_before.d.rectangle((0, 0, 800, 480), fill=255)
    p3_before.d.line((36, 320, 764, 320), fill=0, width=5)
    p3_before.tuantuan(206, 158, 76, "curious", 1, "point")
    _draw_music_box(p3_before, 520, 198, 90, opened=False)
    p3_before.draw_parent_caption(
        "星星八音盒静悄悄，转转拨轮听音符跳出来。",
        book_id=BOOK_ID,
        book_title="互动绘本",
        page_number=3,
        page_total=4,
        action="dial_turn",
        revealed=False,
        question=p3_q,
    )
    _save_art_pgm(p3_before, root / "page3.pgm")

    p3_after = tuantuan_series.Art()
    p3_after.d.rectangle((0, 0, 800, 480), fill=255)
    p3_after.d.line((36, 320, 764, 320), fill=0, width=5)
    p3_after.tuantuan(206, 158, 76, "laugh", 1, "cheer")
    _draw_music_box(p3_after, 520, 198, 90, opened=True)
    p3_after.draw_parent_caption(
        "星星八音盒静悄悄，转转拨轮听音符跳出来。",
        book_id=BOOK_ID,
        book_title="互动绘本",
        page_number=3,
        page_total=4,
        action="dial_turn",
        revealed=True,
        question=p3_q,
    )
    _save_art_pgm(p3_after, root / "page3_reveal.pgm")

    # Page 4 (plain ending page, mono): warm framed finale with TuanTuan & bunny waving
    p4 = tuantuan_series.Art()
    p4.d.rectangle((0, 0, 800, 480), fill=255)
    p4.d.rounded_rectangle((40, 26, 760, 422), radius=24, fill=255, outline=0, width=6)
    p4.d.line((80, 382, 720, 382), fill=0, width=5)
    p4.sun(662, 112, 42)
    p4.star(142, 106, 28, outline=0, width=4)
    p4.tuantuan(288, 196, 98, "curious", 1, "wave")
    p4.bunny(552, 258, 76)
    p4.flower(428, 326, 34)
    p4.draw_parent_caption(
        "大家都出来啦，故事讲完喽，和好朋友挥手再见吧！",
        book_id=BOOK_ID,
        book_title="互动绘本",
        page_number=4,
        page_total=4,
    )
    _save_art_pgm(p4, root / "page4.pgm")


def _write_choice_icons(root: Path) -> None:
    for kind, filename in (("cat", "cat.pgm"), ("rabbit", "rabbit.pgm")):
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp_png = Path(tf.name)
        try:
            tuantuan_series.render_icon(kind, tmp_png, size=96)
            w, h, lum = kpb2.luminance(tmp_png)
            kpb2.write_pgm(root / filename, w, h, lum)
        finally:
            tmp_png.unlink(missing_ok=True)


def source_document() -> dict:
    return {
        "schema_version": 2,
        "package_type": "book",
        "book_id": BOOK_ID,
        "content_id": CONTENT_ID,
        "revision": 1,
        "title": "互动测试绘本" + NOT_CHILD,
        "reviewer": "V9 测试",
        "approved": True,
        "pages": [
            {
                "number": 1,
                "text": "树上有红苹果，轻轻摇一摇。" + NOT_CHILD,
                "approved": True,
                "image": "page1.pgm",
                "image_mode": "grey",
                "audio": "page1.wav",
                "action": "shake",
                "reveal_image": "page1_reveal.pgm",
                "reveal_audio": "reveal1.wav",
            },
            {
                "number": 2,
                "text": "团团捂住眼睛躲猫猫，扣下来再翻开看星星。" + NOT_CHILD,
                "approved": True,
                "image": "page2.pgm",
                "image_mode": "grey",
                "audio": "page2.wav",
                "action": "face_down",
                "reveal_image": "page2_reveal.pgm",
            },
            {
                "number": 3,
                "text": "星星八音盒静悄悄，转转拨轮听音符跳出来。" + NOT_CHILD,
                "approved": True,
                "image": "page3.pgm",
                "image_mode": "mono",
                "audio": "page3.wav",
                "action": "dial_turn",
                "reveal_image": "page3_reveal.pgm",
                "reveal_audio": "reveal3.wav",
                "questions": [
                    {
                        "prompt": "你最喜欢哪个小动物？",
                        "prompt_audio": "q_animal.wav",
                        "approved": True,
                        "like_topic": "favorite_animal",
                        "options": [
                            {
                                "key": "cat",
                                "label": "小猫",
                                "icon": "cat.pgm",
                                "audio": "cat.wav",
                                "x": 144,
                                "y": 336,
                                "like": True,
                            },
                            {
                                "key": "rabbit",
                                "label": "小兔子",
                                "icon": "rabbit.pgm",
                                "audio": "rabbit.wav",
                                "x": 464,
                                "y": 336,
                                "like": True,
                            },
                        ],
                    }
                ],
            },
            {
                "number": 4,
                "text": "大家都出来啦，故事讲完喽。" + NOT_CHILD,
                "approved": True,
                "image": "page4.pgm",
                "image_mode": "mono",
                "audio": "page4.wav",
            },
        ],
    }


def write_source(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    doc = source_document()
    _write_pages(root)
    for n in range(1, 5):
        _tone(root / f"page{n}.wav", 0.5, 420 + 40 * n)
    _tone(root / "reveal1.wav", 0.3, 660)
    _tone(root / "reveal3.wav", 0.3, 784)
    _tone(root / "q_animal.wav", 0.4, 523)
    _write_choice_icons(root)
    _tone(root / "cat.wav", 0.25, 659)
    _tone(root / "rabbit.wav", 0.25, 740)
    source = root / "book.json"
    source.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return source


def build(output: Path) -> dict:
    output = output.resolve()
    target = output / "books" / f"{BOOK_ID}.kpb"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="interactive_test_") as workspace:
        result = make_pack(write_source(Path(workspace)), target, reviewed=True)
    manifest = target.with_name(f"{BOOK_ID}.manifest.json")
    if manifest.exists():
        manifest.replace(output / manifest.name)
    (output / "README-INTERACTIVE-TEST-ONLY.txt").write_text(
        f"NOT CHILD CONTENT. Copy books/{BOOK_ID}.kpb to /books/{BOOK_ID}.kpb for V9 B3 test.\n",
        encoding="utf-8",
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = build(args.output)
    print("INTERACTIVE_TEST_ONLY", result["sha256"], result["package_bytes"])


if __name__ == "__main__":
    main()
