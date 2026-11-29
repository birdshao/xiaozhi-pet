"""Create the KPB2 v4 interactive test book (V9 B3 in-page actions, C++ and CI).

NON-CHILD CONTENT: synthetic PGM pages, icons and sine tones. Test use only.

  python -m tools.make_interactive_test_book --output build/interactive-test

Pages (content_id 905):
  1: action = "shake"     (grey + reveal_audio: apples in tree -> apples on ground)
  2: action = "face_down" (grey, no reveal_audio -> stars shine + built-in chime)
  3: action = "dial_turn" (mono + reveal_audio + post-reveal like question)
  4: plain ending page    (no action)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import tempfile

from tools import kpb2
from tools.make_reader_test_book import NOT_CHILD, _icon, _tone
from tools.story_pack import make_pack

BOOK_ID = "interactive_test"
CONTENT_ID = 905


def _canvas(bg: int = 255) -> bytearray:
    return bytearray([bg]) * (kpb2.WIDTH * kpb2.HEIGHT)


def _rect(lum: bytearray, x0: int, y0: int, w: int, h: int, val: int) -> None:
    row = bytes([val]) * w
    for y in range(max(0, y0), min(kpb2.HEIGHT, y0 + h)):
        lum[y * kpb2.WIDTH + x0:y * kpb2.WIDTH + x0 + w] = row


def _disk(lum: bytearray, cx: int, cy: int, r: int, val: int) -> None:
    r2 = r * r
    for y in range(max(0, cy - r), min(kpb2.HEIGHT, cy + r + 1)):
        dy2 = (y - cy) * (y - cy)
        for x in range(max(0, cx - r), min(kpb2.WIDTH, cx + r + 1)):
            if (x - cx) * (x - cx) + dy2 <= r2:
                lum[y * kpb2.WIDTH + x] = val


def _write_pages(root: Path) -> None:
    # Page 1: tree canopy (grey 170) with 3 apples (black 0) high up -> fallen down.
    p1_before = _canvas(255)
    _rect(p1_before, 370, 220, 60, 180, 85)
    _disk(p1_before, 400, 160, 120, 170)
    for ax in (330, 400, 470):
        _disk(p1_before, ax, 150, 22, 0)
    kpb2.write_pgm(root / "page1.pgm", 800, 480, bytes(p1_before))

    p1_after = _canvas(255)
    _rect(p1_after, 370, 220, 60, 180, 85)
    _disk(p1_after, 400, 160, 120, 170)
    for ax in (290, 400, 510):
        _disk(p1_after, ax, 390, 22, 0)
    kpb2.write_pgm(root / "page1_reveal.pgm", 800, 480, bytes(p1_after))

    # Page 2: bright sky with sun -> dark night sky with bright stars.
    p2_before = _canvas(255)
    _disk(p2_before, 400, 160, 64, 85)
    _rect(p2_before, 80, 360, 640, 40, 170)
    kpb2.write_pgm(root / "page2.pgm", 800, 480, bytes(p2_before))

    p2_after = _canvas(0)
    for sx, sy in ((160, 100), (280, 160), (420, 90), (560, 140), (660, 110), (350, 220)):
        _disk(p2_after, sx, sy, 18, 255)
    _disk(p2_after, 180, 240, 42, 255)
    kpb2.write_pgm(root / "page2_reveal.pgm", 800, 480, bytes(p2_after))

    # Page 3: grass blades -> little cat head peeking above the grass.
    p3_before = _canvas(255)
    for gx in range(120, 680, 56):
        _rect(p3_before, gx, 220, 24, 140, 0)
    kpb2.write_pgm(root / "page3.pgm", 800, 480, bytes(p3_before))

    p3_after = bytearray(p3_before)
    _disk(p3_after, 400, 150, 56, 0)
    _disk(p3_after, 380, 140, 8, 255)
    _disk(p3_after, 420, 140, 8, 255)
    _rect(p3_after, 355, 86, 22, 26, 0)
    _rect(p3_after, 423, 86, 22, 26, 0)
    kpb2.write_pgm(root / "page3_reveal.pgm", 800, 480, bytes(p3_after))

    # Page 4: plain ending page.
    p4 = _canvas(255)
    _rect(p4, 180, 140, 440, 200, 0)
    _rect(p4, 196, 156, 408, 168, 255)
    _disk(p4, 400, 240, 48, 0)
    kpb2.write_pgm(root / "page4.pgm", 800, 480, bytes(p4))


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
                "text": "天要黑啦，扣下来再翻开看星星。" + NOT_CHILD,
                "approved": True,
                "image": "page2.pgm",
                "image_mode": "grey",
                "audio": "page2.wav",
                "action": "face_down",
                "reveal_image": "page2_reveal.pgm",
            },
            {
                "number": 3,
                "text": "草丛动了动，转转拨轮找一找。" + NOT_CHILD,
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
    kpb2.write_pgm(root / "cat.pgm", 96, 96, _icon("circle"))
    kpb2.write_pgm(root / "rabbit.pgm", 96, 96, _icon("square"))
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
