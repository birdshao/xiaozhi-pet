"""团团系列绘本（V8）：从故事脚本生成 KPB2 书源目录，再用现有流水线编译。

故事脚本在 curriculum/stories/tuantuan/*.story.json（原创、3–5 岁、状态草稿）。
本工具做三件事，全部离线可复现，**不替成人审核**：

1. 插画：用 Pillow 画 800x480 的简笔插图（草稿，需要插画师/家长润色）；
2. 朗读：`--tts edge` 走现有流水线 content_pipeline.speech 的 Edge TTS 草稿
   （需要 edge-tts 和 ffmpeg，晓晓 zh-CN-XiaoxiaoNeural，见 docs/LEARNING_REAL_ASSETS_TTS.md）；
   `--tts windows-sapi` 用已安装的 Windows 普通话语音；
   `--tts tone` 只生成轻柔的占位音（测试用，不是朗读）；
3. 写出 book.json 和 DRAFT_STATUS.json。**默认 approved 全为 false**：成人逐页、
   逐题、逐段录音审核后手工改成 true，再 `python -m tools.story_pack pack --reviewed`。

用法：
  python -m tools.tuantuan_series build --output research_content/stories --tts edge
  python -m tools.tuantuan_series build --output build/tuantuan --tts tone      # 测试
  python -m tools.tuantuan_series pack-draft --output build/tuantuan-books     # CI：占位音、
      # 仅用于验证流水线，产出的 .kpb 不是给孩子的成品

脚本格式见 docs/V8_BOOKS.md §5。
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import struct
import tempfile
import wave

from tools import kpb2

ROOT = Path(__file__).resolve().parents[1]
STORY_DIR = ROOT / "curriculum" / "stories" / "tuantuan"
VOICE = "zh-CN-XiaoxiaoNeural"
RATE = 24000
W, H = 800, 480
ICON_SIZE = 96

# ------------------------------------------------------------ the pictures


def _pil():
    from PIL import Image, ImageDraw

    return Image, ImageDraw


class Art:
    """Tiny flat illustration kit. Greys are chosen from 4 levels so the grey
    page and its 1-bit fallback both read well on the ePaper."""

    def __init__(self) -> None:
        image, draw = _pil()
        self.image = image.new("L", (W, H), 255)
        self.d = draw.Draw(self.image)

    # backgrounds ---------------------------------------------------
    def background(self, kind: str) -> None:
        d = self.d
        if kind == "day":
            d.rectangle((0, 0, W, 330), fill=235)
            d.rectangle((0, 330, W, H), fill=170)
        elif kind == "night":
            d.rectangle((0, 0, W, H), fill=85)
            d.rectangle((0, 380, W, H), fill=0)
        elif kind == "room":
            d.rectangle((0, 0, W, H), fill=210)
            d.rectangle((0, 360, W, H), fill=130)
        elif kind == "water":
            d.rectangle((0, 0, W, 250), fill=235)
            d.rectangle((0, 250, W, H), fill=170)
            for y in range(280, H, 40):
                d.arc((60, y, 200, y + 30), 200, 340, fill=255, width=4)
                d.arc((420, y + 12, 560, y + 42), 200, 340, fill=255, width=4)
        elif kind == "garden":
            d.rectangle((0, 0, W, 300), fill=235)
            d.rectangle((0, 300, W, 365), fill=170)
            d.rectangle((0, 365, W, H), fill=85)
            for y in (392, 424, 456):
                d.line((40, y, W - 40, y), fill=170, width=3)
        elif kind == "rain":
            d.rectangle((0, 0, W, 330), fill=170)
            d.rectangle((0, 330, W, H), fill=85)
            for px, py in ((170, 410), (610, 425)):
                d.ellipse((px - 75, py - 16, px + 75, py + 16), fill=235, outline=0, width=3)
        elif kind == "clinic":
            d.rectangle((0, 0, W, 350), fill=235)
            d.line((0, 350, W, 350), fill=0, width=4)
            d.rectangle((0, 350, W, H), fill=170)
        elif kind == "park":
            d.rectangle((0, 0, W, 310), fill=235)
            d.rectangle((0, 310, W, H), fill=170)
            d.polygon([(0, 430), (W, 395), (W, 455), (0, H)], fill=255, outline=85, width=3)
        else:
            raise ValueError(f"unknown background {kind}")

    # props ---------------------------------------------------------
    def sun(self, x, y, s):
        for k in range(8):
            a = k * math.pi / 4
            self.d.line((x + math.cos(a) * s * 1.2, y + math.sin(a) * s * 1.2,
                         x + math.cos(a) * s * 1.7, y + math.sin(a) * s * 1.7), fill=0, width=6)
        self.d.ellipse((x - s, y - s, x + s, y + s), fill=255, outline=0, width=5)

    def moon(self, x, y, s):
        self.d.ellipse((x - s, y - s, x + s, y + s), fill=255, outline=0, width=4)
        self.d.ellipse((x - s * 0.2, y - s * 1.1, x + s * 1.5, y + s * 0.7), fill=85)

    def star(self, x, y, s, *, outline=170, width=1):
        pts = []
        for k in range(10):
            r = s if k % 2 == 0 else s * 0.45
            a = -math.pi / 2 + k * math.pi / 5
            pts.append((x + math.cos(a) * r, y + math.sin(a) * r))
        self.d.polygon(pts, fill=255, outline=outline, width=width)

    def cloud(self, x, y, s):
        for dx, r in ((-s, 0.6), (0, 0.85), (s, 0.6)):
            self.d.ellipse((x + dx - s * r, y - s * r, x + dx + s * r, y + s * r),
                           fill=255, outline=170, width=3)

    def tree(self, x, y, s):
        self.d.rectangle((x - s * 0.15, y, x + s * 0.15, y + s), fill=85)
        self.d.ellipse((x - s * 0.7, y - s * 0.9, x + s * 0.7, y + s * 0.3), fill=130,
                       outline=0, width=4)

    def flower(self, x, y, s):
        self.d.line((x, y, x, y + s * 1.6), fill=0, width=4)
        for k in range(6):
            a = k * math.pi / 3
            cx, cy = x + math.cos(a) * s * 0.6, y + math.sin(a) * s * 0.6
            self.d.ellipse((cx - s * 0.4, cy - s * 0.4, cx + s * 0.4, cy + s * 0.4),
                           fill=255, outline=0, width=3)
        self.d.ellipse((x - s * 0.3, y - s * 0.3, x + s * 0.3, y + s * 0.3), fill=85, outline=0)

    def butterfly(self, x, y, s):
        for sx in (-1, 1):
            self.d.ellipse((x + sx * s * 0.9 - s * 0.8, y - s * 0.9, x + sx * s * 0.9 + s * 0.8,
                            y + s * 0.5), fill=255, outline=0, width=3)
        self.d.line((x, y - s * 0.5, x, y + s * 0.8), fill=0, width=5)

    def ball(self, x, y, s):
        self.d.ellipse((x - s, y - s, x + s, y + s), fill=255, outline=0, width=5)
        self.d.arc((x - s, y - s, x + s, y + s), 40, 140, fill=0, width=5)
        self.d.line((x - s, y, x + s, y), fill=0, width=4)

    def path(self, x, y, s):  # a road that forks left and right
        self.d.polygon([(x - s * 0.25, H), (x + s * 0.25, H), (x + s * 0.2, y + s * 0.5),
                        (x + s * 1.9, y - s * 0.4), (x + s * 1.6, y - s * 0.55),
                        (x, y + s * 0.2), (x - s * 1.6, y - s * 0.55), (x - s * 1.9, y - s * 0.4),
                        (x - s * 0.2, y + s * 0.5)], fill=235, outline=0)

    def bunny(self, x, y, s):
        d = self.d
        d.ellipse((x - s * 0.9, y - s * 0.2, x + s * 0.9, y + s * 1.2), fill=255, outline=0, width=4)
        d.ellipse((x - s * 0.6, y - s * 1.0, x + s * 0.6, y + s * 0.2), fill=255, outline=0, width=4)
        for sx in (-1, 1):
            d.ellipse((x + sx * s * 0.35 - s * 0.18, y - s * 2.0, x + sx * s * 0.35 + s * 0.18,
                       y - s * 0.7), fill=255, outline=0, width=4)
            d.ellipse((x + sx * s * 0.22 - s * 0.07, y - s * 0.55, x + sx * s * 0.22 + s * 0.07,
                       y - s * 0.4), fill=0)
        d.ellipse((x - s * 0.06, y - s * 0.3, x + s * 0.06, y - s * 0.18), fill=85)

    def duck(self, x, y, s):
        d = self.d
        d.ellipse((x - s, y - s * 0.4, x + s, y + s * 0.8), fill=255, outline=0, width=4)
        d.ellipse((x + s * 0.4, y - s * 1.0, x + s * 1.3, y - s * 0.1), fill=255, outline=0, width=4)
        d.polygon([(x + s * 1.25, y - s * 0.65), (x + s * 1.8, y - s * 0.5),
                   (x + s * 1.25, y - s * 0.4)], fill=85, outline=0)
        d.ellipse((x + s * 0.85, y - s * 0.75, x + s * 0.95, y - s * 0.65), fill=0)

    def fish(self, x, y, s):
        d = self.d
        d.ellipse((x - s, y - s * 0.5, x + s, y + s * 0.5), fill=255, outline=0, width=4)
        d.polygon([(x - s, y), (x - s * 1.7, y - s * 0.5), (x - s * 1.7, y + s * 0.5)],
                  fill=255, outline=0)
        d.ellipse((x + s * 0.45, y - s * 0.2, x + s * 0.6, y - s * 0.05), fill=0)

    def doll(self, x, y, s):
        d = self.d
        d.ellipse((x - s * 0.5, y - s * 1.4, x + s * 0.5, y - s * 0.4), fill=255, outline=0, width=4)
        d.rounded_rectangle((x - s * 0.7, y - s * 0.4, x + s * 0.7, y + s * 0.9), s * 0.2,
                            fill=170, outline=0, width=4)
        d.ellipse((x - s * 0.2, y - s * 1.0, x - s * 0.1, y - s * 0.9), fill=0)
        d.ellipse((x + s * 0.1, y - s * 1.0, x + s * 0.2, y - s * 0.9), fill=0)

    def window(self, x, y, s):
        self.d.rectangle((x - s, y - s, x + s, y + s), fill=85, outline=0, width=8)
        self.d.line((x, y - s, x, y + s), fill=0, width=6)
        self.d.line((x - s, y, x + s, y), fill=0, width=6)

    def bed(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s * 1.6, y, x + s * 1.6, y + s * 0.9), s * 0.2, fill=255,
                            outline=0, width=5)
        d.rounded_rectangle((x - s * 1.5, y + s * 0.3, x + s * 1.5, y + s * 1.1), s * 0.25,
                            fill=170, outline=0, width=5)
        d.rounded_rectangle((x - s * 1.45, y - s * 0.15, x - s * 0.5, y + s * 0.35), s * 0.2,
                            fill=255, outline=0, width=4)

    def basin(self, x, y, s):
        self.d.ellipse((x - s, y, x + s, y + s * 0.6), fill=235, outline=0, width=5)
        for k in range(3):
            self.d.ellipse((x - s * 0.5 + k * s * 0.4, y - s * 0.3 - k * s * 0.15,
                            x - s * 0.5 + k * s * 0.4 + s * 0.25, y - s * 0.05 - k * s * 0.15),
                           fill=255, outline=0, width=3)

    def postbox(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s, y - s * .66, x + s, y + s * .66),
                            s * .12, fill=235, outline=0, width=5)
        d.rounded_rectangle((x - s * .59, y - s * .42, x + s * .59, y - s * .24),
                            s * .06, fill=0)
        d.rectangle((x - s * .35, y - s * .01, x + s * .35, y + s * .45),
                    fill=255, outline=0, width=3)
        d.line((x - s * .35, y, x, y + s * .24, x + s * .35, y), fill=0, width=3)

    def night_window(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s, y - s * .72, x + s, y + s * .72),
                            radius=14, fill=85, outline=0, width=5)
        self.moon(x + s * .38, y - s * .05, s * .35)
        self.star(x - s * .55, y - s * .30, s * .12)
        self.star(x - s * .18, y + s * .26, s * .09)
        d.line((x - s * 1.12, y + s * .75, x + s * 1.12, y + s * .75), fill=0, width=6)

    def folded_towel(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s, y - s * .42, x + s, y + s * .42),
                            radius=8, fill=255, outline=0, width=4)
        d.line((x - s * .77, y + s * .18, x + s * .77, y + s * .18), fill=85, width=4)

    def toy_basket(self, x, y, s):
        d = self.d
        d.arc((x - s * .75, y - s * .85, x + s * .75, y + s * .50), 175, 365, fill=0, width=5)
        d.rounded_rectangle((x - s, y - s * .2, x + s, y + s * .60),
                            radius=9, fill=255, outline=0, width=4)
        for offset in (-.55, 0, .55):
            d.line((x + s * offset, y + s * .05, x + s * offset, y + s * .40),
                   fill=85, width=4)

    def bed_cover(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s * 1.46, y - s * .21, x + s * 1.46, y + s * .69),
                            radius=17, fill=255, outline=0, width=5)
        d.rounded_rectangle((x - s * 1.46, y - s * .21, x + s * 1.46, y + s * .02),
                            radius=8, fill=85, outline=0, width=4)
        for offset in (-.72, 0, .72):
            self.star(x + s * offset, y + s * .34, s * .12, outline=85, width=3)

    def wagon(self, x, y, s):
        d = self.d
        d.line((x - s * .82, y - s * .64, x - s * .60, y + s * .10), fill=0, width=5)
        d.line((x - s * 1.04, y - s * .64, x - s * .64, y - s * .64), fill=0, width=5)
        d.rounded_rectangle((x - s * .83, y - s * .13, x + s, y + s * .42),
                            radius=s * .13, fill=255, outline=0, width=4)
        d.line((x - s * .64, y + s * .13, x + s * .80, y + s * .13), fill=85, width=4)
        for offset in (-.48, .59):
            cx = x + s * offset
            d.ellipse((cx - s * .21, y + s * .29, cx + s * .21, y + s * .71),
                      fill=0, outline=255, width=2)
            d.ellipse((cx - s * .072, y + s * .42, cx + s * .072, y + s * .56), fill=255)

    def leaf(self, x, y, s):
        d = self.d
        d.polygon(((x - s, y + s * .66), (x - s * .85, y - s * .05),
                   (x - s * .38, y - s * .63), (x + s, y - s * .86),
                   (x + s * .71, y + s * .17), (x + s * .20, y + s * .59)),
                  fill=255, outline=0, width=4)
        d.line((x - s, y + s * .66, x + s * .66, y - s * .59), fill=0, width=4)
        d.line((x - s * .05, y - s * .05, x - s * .12, y - s * .43), fill=0, width=3)

    def pup(self, x, y, s):
        self.d.ellipse((x - s * .69, y + s * .38, x + s * .69, y + s * 1.66),
                       fill=255, outline=0, width=5)
        self.d.arc((x + s * .38, y + s * .47, x + s * 1.20, y + s * 1.39),
                   320, 100, fill=0, width=6)
        self.d.line((x - s * .42, y + s * .77, x + s * .42, y + s * .77), fill=85, width=5)
        self.dog(x, y, s)

    def paw_right(self, x, y, s):
        self._reach(x, y, s, 1)

    def paw_left(self, x, y, s):
        self._reach(x, y, s, -1)

    def _reach(self, x, y, s, direction):
        d = self.d
        d.line((x - direction * s * .71, y + s * .26,
                x + direction * s * .53, y - s * .18), fill=0, width=6)
        end = x + direction * s * .60
        d.ellipse((end - s * .20, y - s * .36, end + s * .20, y + s * .03),
                  fill=255, outline=0, width=4)

    def speech_bubble(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s, y - s * .58, x + s, y + s * .48),
                            radius=14, fill=255, outline=0, width=4)
        d.polygon(((x - s * .46, y + s * .43), (x - s * .55, y + s * .75),
                   (x - s * .08, y + s * .43)), fill=255, outline=0, width=3)
        for offset in (-.43, 0, .43):
            dot = x + offset * s
            d.ellipse((dot - 4, y - 5, dot + 4, y + 3), fill=0)

    def round_card(self, x, y, s):
        self.d.ellipse((x - s, y - s, x + s, y + s), fill=255, outline=0, width=5)

    def square_card(self, x, y, s):
        self.d.rectangle((x - s, y - s, x + s, y + s), fill=255, outline=0, width=5)

    def stamp(self, x, y, s):
        self.star(x, y, s, outline=0, width=5)

    def raindrop(self, x, y, s):
        self.d.polygon([(x, y - s), (x - s * .4, y), (x + s * .4, y)], fill=0)
        self.d.ellipse((x - s * .4, y - s * .3, x + s * .4, y + s * .53), fill=0)

    def pot(self, x, y, s):
        d = self.d
        d.polygon([(x - s, y), (x - s * .67, y + s), (x + s * .67, y + s),
                   (x + s, y)], fill=170, outline=0, width=4)
        d.ellipse((x - s, y - s * .22, x + s, y + s * .22), fill=235, outline=0, width=4)

    def bird(self, x, y, s):
        d = self.d
        d.polygon([(x - s * .5, y + s * .1), (x - s, y - s * .2),
                   (x - s * .55, y + s * .52)], fill=170, outline=0, width=2)
        d.ellipse((x - s * .65, y - s * .3, x + s * .66, y + s * .65),
                  fill=255, outline=0, width=3)
        d.ellipse((x + s * .08, y - s * .67, x + s * .77, y + s * .05),
                  fill=255, outline=0, width=3)
        d.polygon([(x + s * .73, y - s * .37), (x + s, y - s * .23),
                   (x + s * .73, y - s * .13)], fill=0)
        d.ellipse((x + s * .47, y - s * .43, x + s * .57, y - s * .3), fill=0)
        d.arc((x - s * .48, y - s * .05, x + s * .22, y + s * .44),
              12, 169, fill=0, width=3)

    def dog(self, x, y, s):
        d = self.d
        d.ellipse((x - s * .73, y - s * .65, x + s * .73, y + s * .72),
                  fill=255, outline=0, width=3)
        for direction in (-1, 1):
            cx = x + direction * s * .67
            d.ellipse((cx - s * .24, y - s * .48, cx + s * .24, y + s * .46),
                      fill=85, outline=0, width=3)
            cx = x + direction * s * .28
            d.ellipse((cx - s * .07, y - s * .15, cx + s * .07, y + s * .02), fill=0)
        d.ellipse((x - s * .16, y + s * .09, x + s * .16, y + s * .27), fill=0)
        d.arc((x - s * .23, y + s * .16, x + s * .23, y + s * .48),
              12, 168, fill=0, width=3)

    def awning(self, x, y, s):
        self.d.rectangle((x - s, y - s * .12, x + s, y + s * .12),
                         fill=85, outline=0, width=4)
        self.d.line((x - s * .85, y + s * .12, x - s * .85, H), fill=85, width=5)

    def tile(self, x, y, s):
        self.d.polygon([(x - s * .7, y - s * .25), (x + s * .7, y - s * .25),
                        (x + s, y + s * .25), (x - s, y + s * .25)],
                       fill=235, outline=0, width=3)

    def garden_bed(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s * 1.4, y - s * .32, x + s * 1.4, y + s * .42),
                            radius=10, fill=170, outline=0, width=4)
        d.rectangle((x - s * 1.25, y - s * .18, x + s * 1.25, y + s * .25),
                    fill=85, outline=0, width=3)
        for dy in (-0.04, 0.10):
            d.line((x - s * 1.1, y + s * dy, x + s * 1.1, y + s * dy), fill=255, width=2)

    def sprout(self, x, y, s):
        d = self.d
        d.pieslice((x - s * .7, y + s * .1, x + s * .7, y + s * .8), 180, 360,
                   fill=85, outline=0, width=3)
        d.line((x, y + s * .2, x, y - s * .45), fill=0, width=5)
        for sx in (-1, 1):
            d.ellipse((x + sx * s * .42 - s * .38, y - s * .72,
                       x + sx * s * .42 + s * .38, y - s * .22),
                      fill=255, outline=0, width=4)

    def watering_can(self, x, y, s):
        d = self.d
        d.arc((x - s * .65, y - s * .85, x + s * .45, y + s * .15), 160, 30, fill=0, width=5)
        d.line((x + s * .42, y + s * .05, x + s * 1.05, y - s * .42), fill=0, width=7)
        d.ellipse((x + s * .92, y - s * .58, x + s * 1.20, y - s * .28),
                  fill=170, outline=0, width=3)
        d.rounded_rectangle((x - s * .62, y - s * .35, x + s * .52, y + s * .52),
                            radius=10, fill=255, outline=0, width=4)
        for dx, dy in ((1.28, -0.10), (1.42, 0.14), (1.18, 0.22)):
            self.raindrop(x + s * dx, y + s * dy, s * .18)

    def carrot(self, x, y, s):
        d = self.d
        for angle in (-0.45, 0.0, 0.45):
            lx = x + math.sin(angle) * s * .38
            d.ellipse((lx - s * .18, y - s * 1.05, lx + s * .18, y - s * .35),
                      fill=85, outline=0, width=3)
        d.polygon([(x - s * .48, y - s * .42), (x + s * .48, y - s * .42),
                   (x + s * .12, y + s * .88), (x - s * .12, y + s * .88)],
                  fill=170, outline=0, width=4)
        for ry in (-0.12, 0.18, 0.48):
            w = s * (0.28 - ry * 0.22)
            d.line((x - w, y + s * ry, x + w, y + s * ry), fill=0, width=3)

    def apple(self, x, y, s):
        d = self.d
        d.ellipse((x - s * .78, y - s * .58, x + s * .78, y + s * .78),
                  fill=170, outline=0, width=4)
        d.arc((x - s * .48, y - s * .32, x - s * .08, y + s * .22), 110, 250, fill=255, width=4)
        d.line((x, y - s * .55, x + s * .08, y - s * .92), fill=0, width=5)
        d.ellipse((x + s * .06, y - s * .95, x + s * .52, y - s * .62),
                  fill=255, outline=0, width=3)

    def apple_tree(self, x, y, s):
        d = self.d
        d.rectangle((x - s * .18, y, x + s * .18, y + s * 1.05), fill=85, outline=0, width=4)
        d.ellipse((x - s * .88, y - s * .98, x + s * .88, y + s * .32),
                  fill=170, outline=0, width=4)
        for ax, ay in ((-0.38, -0.45), (0.36, -0.38), (0.02, -0.05)):
            self.apple(x + s * ax, y + s * ay, s * .24)

    def harvest_basket(self, x, y, s):
        self.carrot(x - s * .36, y - s * .28, s * .46)
        self.apple(x + s * .32, y - s * .22, s * .38)
        self.toy_basket(x, y + s * .12, s)

    def lotus_umbrella(self, x, y, s):
        d = self.d
        d.line((x, y - s * .15, x - s * .12, y + s * 1.05), fill=0, width=5)
        d.arc((x - s * .36, y + s * .82, x - s * .04, y + s * 1.18), 0, 180, fill=0, width=5)
        d.pieslice((x - s * 1.05, y - s * .75, x + s * 1.05, y + s * .45),
                   180, 360, fill=255, outline=0, width=4)
        for dx in (-0.52, 0.0, 0.52):
            d.line((x, y - s * .15, x + s * dx, y - s * .58), fill=85, width=3)

    def puddle(self, x, y, s):
        d = self.d
        d.ellipse((x - s * 1.2, y - s * .28, x + s * 1.2, y + s * .28),
                  fill=255, outline=0, width=3)
        d.arc((x - s * .7, y - s * .14, x + s * .7, y + s * .14), 10, 170, fill=85, width=3)

    def frog(self, x, y, s):
        d = self.d
        d.ellipse((x - s * .95, y + s * .25, x + s * .95, y + s * .72),
                  fill=255, outline=0, width=3)
        d.ellipse((x - s * .68, y - s * .42, x + s * .68, y + s * .48),
                  fill=170, outline=0, width=4)
        for sx in (-1, 1):
            cx = x + sx * s * .34
            d.ellipse((cx - s * .22, y - s * .72, cx + s * .22, y - s * .28),
                      fill=255, outline=0, width=4)
            d.ellipse((cx - s * .08, y - s * .56, cx + s * .08, y - s * .40), fill=0)
        d.arc((x - s * .35, y - s * .15, x + s * .35, y + s * .25), 15, 165, fill=0, width=4)

    def rainbow(self, x, y, s):
        d = self.d
        for radius, shade in ((1.0, 85), (0.82, 170), (0.64, 255), (0.46, 235)):
            r = s * radius
            d.pieslice((x - r, y - r, x + r, y + r), 180, 360, fill=shade, outline=0, width=3)
        d.line((x - s * 1.04, y, x + s * 1.04, y), fill=235, width=6)

    def music_note(self, x, y, s):
        d = self.d
        for dx in (-0.36, 0.36):
            nx = x + s * dx
            d.ellipse((nx - s * .22, y + s * .18, nx + s * .18, y + s * .48), fill=0)
            d.line((nx + s * .14, y + s * .30, nx + s * .14, y - s * .48), fill=0, width=4)
        d.line((x - s * .22, y - s * .48, x + s * .50, y - s * .62), fill=0, width=6)

    def market_stall(self, x, y, s):
        d = self.d
        for post in (-0.88, 0.88):
            d.line((x + s * post, y - s * .55, x + s * post, y + s * .65), fill=0, width=5)
        for idx in range(4):
            x0 = x - s + idx * s * 0.5
            d.rectangle((x0, y - s * .82, x0 + s * 0.5, y - s * .48),
                        fill=255 if idx % 2 == 0 else 85, outline=0, width=3)
        d.rounded_rectangle((x - s, y + s * .05, x + s, y + s * .68),
                            radius=8, fill=170, outline=0, width=4)

    def mama_cat(self, x, y, s):
        self.tuantuan(x, y, s, "happy")
        self.d.polygon([(x - s * .68, y + s * .88), (x + s * .68, y + s * .88),
                        (x + s * .82, y + s * 1.88), (x - s * .82, y + s * 1.88)],
                       fill=170, outline=0, width=4)
        self.star(x, y + s * 1.38, s * .22, outline=0, width=3)

    def shopping_bag(self, x, y, s):
        d = self.d
        d.arc((x - s * .42, y - s * .88, x + s * .42, y - s * .05), 180, 360, fill=0, width=5)
        d.rounded_rectangle((x - s * .68, y - s * .38, x + s * .68, y + s * .68),
                            radius=10, fill=255, outline=0, width=4)
        self.star(x, y + s * .15, s * .26, outline=0, width=3)

    def bear_vendor(self, x, y, s):
        d = self.d
        for sx in (-1, 1):
            d.ellipse((x + sx * s * .58 - s * .26, y - s * .92,
                       x + sx * s * .58 + s * .26, y - s * .40),
                      fill=170, outline=0, width=4)
        d.ellipse((x - s * .78, y + s * .45, x + s * .78, y + s * 1.75),
                  fill=255, outline=0, width=4)
        d.ellipse((x - s * .78, y - s * .75, x + s * .78, y + s * .68),
                  fill=170, outline=0, width=4)
        d.ellipse((x - s * .35, y - s * .05, x + s * .35, y + s * .48),
                  fill=255, outline=0, width=3)
        for sx in (-1, 1):
            d.ellipse((x + sx * s * .28 - s * .08, y - s * .25,
                       x + sx * s * .28 + s * .08, y - s * .08), fill=0)
        d.ellipse((x - s * .12, y + s * .02, x + s * .12, y + s * .18), fill=0)
        d.arc((x - s * .22, y + s * .12, x + s * .22, y + s * .38), 15, 165, fill=0, width=3)

    def doctor_bear(self, x, y, s):
        self.bear_vendor(x, y, s)
        d = self.d
        d.line((x - s * .62, y - s * .52, x + s * .62, y - s * .52), fill=0, width=4)
        d.ellipse((x - s * .22, y - s * .74, x + s * .22, y - s * .30),
                  fill=255, outline=0, width=4)
        d.line((x, y + s * .68, x, y + s * 1.68), fill=0, width=3)

    def stethoscope(self, x, y, s):
        d = self.d
        d.arc((x - s * .65, y - s * .85, x + s * .65, y + s * .15), 0, 180, fill=0, width=5)
        for sx in (-1, 1):
            d.line((x + sx * s * .65, y - s * .35, x + sx * s * .48, y - s * .78), fill=0, width=5)
            d.ellipse((x + sx * s * .48 - s * .10, y - s * .88,
                       x + sx * s * .48 + s * .10, y - s * .68), fill=0)
        d.line((x, y + s * .15, x, y + s * .45), fill=0, width=5)
        d.ellipse((x - s * .42, y + s * .32, x + s * .42, y + s * .98),
                  fill=255, outline=0, width=4)
        d.polygon([(x, y + s * .84), (x - s * .22, y + s * .60),
                   (x - s * .10, y + s * .46), (x, y + s * .56),
                   (x + s * .10, y + s * .46), (x + s * .22, y + s * .60)],
                  fill=85, outline=0, width=2)

    def height_chart(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s * .28, y - s * 1.2, x + s * .28, y + s * 1.2),
                            radius=8, fill=255, outline=0, width=4)
        for idx in range(7):
            ty = y - s * 0.95 + idx * s * 0.32
            w = s * (0.20 if idx % 2 == 0 else 0.12)
            d.line((x - s * .26, ty, x - s * .26 + w * 2, ty), fill=0, width=3)
        self.star(x, y - s * 1.42, s * .26, outline=0, width=3)

    def check_light(self, x, y, s):
        d = self.d
        d.rounded_rectangle((x - s * .65, y - s * .18, x + s * .25, y + s * .18),
                            radius=6, fill=255, outline=0, width=4)
        for angle in (-0.35, 0.0, 0.35):
            d.line((x + s * .32, y, x + s * .88, y + math.sin(angle) * s * .55),
                   fill=0, width=3)

    def brave_badge(self, x, y, s):
        d = self.d
        d.polygon([(x - s * .35, y + s * .30), (x - s * .55, y + s * .98),
                   (x - s * .12, y + s * .72)], fill=170, outline=0, width=3)
        d.polygon([(x + s * .35, y + s * .30), (x + s * .55, y + s * .98),
                   (x + s * .12, y + s * .72)], fill=170, outline=0, width=3)
        d.ellipse((x - s * .68, y - s * .68, x + s * .68, y + s * .68),
                  fill=255, outline=0, width=4)
        self.star(x, y, s * .46, outline=0, width=4)

    def slide(self, x, y, s):
        d = self.d
        d.line((x - s * .95, y + s * .85, x - s * .48, y - s * .68), fill=0, width=5)
        d.line((x - s * .65, y + s * .85, x - s * .18, y - s * .68), fill=0, width=5)
        for step in range(4):
            t = (step + 1) / 5
            ly = y + s * .85 - t * s * 1.53
            lx = x - s * .95 + t * s * .47
            d.line((lx, ly, lx + s * .30, ly), fill=0, width=4)
        d.rectangle((x - s * .52, y - s * .78, x + s * .02, y - s * .60),
                    fill=170, outline=0, width=4)
        d.arc((x - s * .50, y - s * 1.05, x, y - s * .55), 180, 360, fill=0, width=4)
        d.polygon([(x - s * .04, y - s * .72), (x + s * 1.08, y + s * .72),
                   (x + s * .82, y + s * .88), (x - s * .22, y - s * .54)],
                  fill=255, outline=0, width=5)

    def seesaw(self, x, y, s):
        d = self.d
        d.polygon([(x, y - s * .05), (x - s * .34, y + s * .52), (x + s * .34, y + s * .52)],
                  fill=85, outline=0, width=4)
        d.polygon([(x - s * 1.25, y - s * .32), (x + s * 1.25, y + s * .12),
                   (x + s * 1.22, y + s * .28), (x - s * 1.28, y - s * .16)],
                  fill=255, outline=0, width=4)
        d.line((x - s * .88, y - s * .26, x - s * .84, y - s * .52), fill=0, width=4)
        d.line((x + s * .88, y + s * .06, x + s * .92, y - s * .20), fill=0, width=4)

    def crescent_cradle(self, x, y, s):
        pts = []
        for k in range(25):
            a = -0.62 * math.pi + k * (1.35 * math.pi / 24)
            pts.append((x + math.cos(a) * s, y + math.sin(a) * s))
        for k in range(24, -1, -1):
            a = -0.46 * math.pi + k * (1.05 * math.pi / 24)
            pts.append((x + s * 0.34 + math.cos(a) * s * 0.76,
                        y - s * 0.10 + math.sin(a) * s * 0.76))
        self.d.polygon(pts, fill=255, outline=0, width=4)
        self.d.arc((x - s * 0.55, y - s * 0.12, x - s * 0.22, y + s * 0.14),
                   10, 170, fill=0, width=3)

    def sleepy_cloud(self, x, y, s):
        self.cloud(x, y, s)
        for sx in (-0.32, 0.32):
            cx = x + sx * s
            self.d.arc((cx - s * .16, y - s * .12, cx + s * .16, y + s * .12),
                       15, 165, fill=0, width=3)

    def lantern_glow(self, x, y, s):
        d = self.d
        d.pieslice((x - s * .58, y - s * .62, x + s * .58, y + s * .42),
                   180, 360, fill=255, outline=0, width=4)
        d.rounded_rectangle((x - s * .68, y - s * .10, x + s * .68, y + s * .18),
                            radius=6, fill=85, outline=0, width=4)
        self.star(x, y - s * .28, s * .18, outline=0, width=2)

    def curtain_window(self, x, y, s):
        self.night_window(x, y, s)
        for sx in (-1, 1):
            cx = x + sx * s * .86
            self.d.rounded_rectangle((cx - s * .22, y - s * .74, cx + s * .22, y + s * .74),
                                     radius=10, fill=255, outline=0, width=4)

    # the cat -------------------------------------------------------
    def tuantuan(self, x, y, s, mood="happy", turn=0):
        """TuanTuan: a round white cat. (x, y) = head centre, s = head radius."""
        d = self.d
        d.ellipse((x - s * 0.9, y + s * 0.6, x + s * 0.9, y + s * 2.0), fill=255, outline=0, width=5)
        for sx in (-1, 1):
            d.polygon([(x + sx * s * 0.95, y - s * 0.1), (x + sx * s * 0.75, y - s * 1.35),
                       (x + sx * s * 0.2, y - s * 0.85)], fill=255, outline=0)
            d.polygon([(x + sx * s * 0.8, y - s * 0.3), (x + sx * s * 0.72, y - s * 1.0),
                       (x + sx * s * 0.4, y - s * 0.75)], fill=170)
        d.ellipse((x - s, y - s, x + s, y + s), fill=255, outline=0, width=5)
        ex = turn * s * 0.12
        for sx in (-1, 1):
            cx, cy = x + sx * s * 0.38 + ex, y - s * 0.12
            if mood == "sleepy":
                d.arc((cx - s * 0.2, cy - s * 0.1, cx + s * 0.2, cy + s * 0.2), 0, 180, fill=0,
                      width=5)
            elif mood == "surprised":
                d.ellipse((cx - s * 0.17, cy - s * 0.2, cx + s * 0.17, cy + s * 0.2), fill=0)
            else:
                d.ellipse((cx - s * 0.12, cy - s * 0.15, cx + s * 0.12, cy + s * 0.15), fill=0)
        d.polygon([(x + ex - s * 0.1, y + s * 0.18), (x + ex + s * 0.1, y + s * 0.18),
                   (x + ex, y + s * 0.3)], fill=85)
        if mood == "surprised":
            d.ellipse((x + ex - s * 0.1, y + s * 0.38, x + ex + s * 0.1, y + s * 0.6), outline=0,
                      width=4)
        elif mood == "yawn":
            d.ellipse((x + ex - s * 0.18, y + s * 0.35, x + ex + s * 0.18, y + s * 0.75),
                      fill=85, outline=0, width=4)
        else:
            d.arc((x + ex - s * 0.25, y + s * 0.2, x + ex, y + s * 0.5), 20, 160, fill=0, width=4)
            d.arc((x + ex, y + s * 0.2, x + ex + s * 0.25, y + s * 0.5), 20, 160, fill=0, width=4)
        for sx in (-1, 1):
            for k in (-1, 0, 1):
                d.line((x + sx * s * 0.55, y + s * 0.28 + k * s * 0.08, x + sx * s * 1.05,
                        y + s * 0.2 + k * s * 0.18), fill=0, width=3)

    # icons for the question cards ----------------------------------
    def save(self, path: Path) -> None:
        self.image.save(path, format="PNG")


PROP_NAMES = ("sun", "moon", "star", "cloud", "tree", "flower", "butterfly", "ball", "path",
              "bunny", "duck", "fish", "doll", "window", "bed", "basin", "postbox",
              "round_card", "square_card", "stamp", "raindrop", "pot", "bird", "dog", "awning",
              "tile", "night_window", "folded_towel", "toy_basket", "bed_cover",
              "wagon", "leaf", "pup", "paw_right", "paw_left", "speech_bubble",
              "garden_bed", "sprout", "watering_can", "carrot", "apple", "apple_tree",
              "harvest_basket", "lotus_umbrella", "puddle", "frog", "rainbow", "music_note",
              "market_stall", "mama_cat", "shopping_bag", "bear_vendor", "doctor_bear",
              "stethoscope", "height_chart", "check_light", "brave_badge", "slide", "seesaw",
              "crescent_cradle", "sleepy_cloud", "lantern_glow", "curtain_window")


def render_page(art_spec: dict, target: Path) -> None:
    art = Art()
    art.background(art_spec["bg"])
    for layer in ("props", "foreground"):
        if layer == "foreground" and art_spec.get("cat"):
            art.tuantuan(*art_spec["cat"])
        for name, x, y, s in art_spec.get(layer, []):
            if name not in PROP_NAMES:
                raise ValueError(f"unknown prop {name}")
            getattr(art, name)(x, y, s)
    art.save(target)


def render_icon(kind: str, target: Path, size: int = ICON_SIZE) -> None:
    image_mod, draw_mod = _pil()
    image = image_mod.new("L", (size, size), 255)
    d = draw_mod.Draw(image)
    d.rectangle((0, 0, size - 1, size - 1), outline=0, width=4)
    c = size // 2
    if kind == "left":
        d.polygon([(14, c), (c, 16), (c, size - 16)], fill=0)
        d.rectangle((c, c - 10, size - 14, c + 10), fill=0)
    elif kind == "right":
        d.polygon([(size - 14, c), (c, 16), (c, size - 16)], fill=0)
        d.rectangle((14, c - 10, c, c + 10), fill=0)
    elif kind == "invite":
        d.rounded_rectangle((17, 22, size - 17, size - 32), radius=10, outline=0, width=5)
        d.line((35, size - 31, 31, size - 19, 50, size - 31), fill=0, width=4)
        for delta in (-14, 0, 14):
            d.ellipse((c + delta - 3, c - 9, c + delta + 3, c - 3), fill=0)
    elif kind == "pause":
        for delta in (-11, 11):
            d.rounded_rectangle((c + delta - 5, 22, c + delta + 5, size - 22),
                                radius=4, fill=0)
    elif kind in ("ball", "doll", "bird", "dog", "wagon", "leaf", "carrot", "apple",
                  "lotus_umbrella", "rainbow", "stethoscope", "slide", "crescent_cradle"):
        art = Art()
        art.image = image
        art.d = d
        radii = {"ball": 28, "doll": 28, "wagon": 35, "leaf": 35, "carrot": 32, "apple": 32,
                 "lotus_umbrella": 32, "rainbow": 36, "stethoscope": 32, "slide": 32,
                 "crescent_cradle": 32}
        dy = 8 if kind == "doll" else 14 if kind == "rainbow" else 4 if kind == "carrot" else 0
        getattr(art, kind)(c, c + dy, radii.get(kind, 39))
    elif kind == "moon":
        art = Art()
        art.image = image
        art.d = d
        art.crescent_cradle(c, c, 32)
    elif kind in ("two", "three"):
        offsets = (-18, 18) if kind == "two" else (-24, 0, 24)
        for dx in offsets:
            d.ellipse((c + dx - 9, c - 9, c + dx + 9, c + 9), fill=0)
    else:
        raise ValueError(f"unknown icon {kind}")
    image.save(target, format="PNG")


# --------------------------------------------------------------- the voice


def tone(text: str, target: Path) -> None:
    """Soft placeholder tone, length follows the text. NOT narration."""
    seconds = max(0.6, min(14.0, 0.28 * len(text)))
    samples = int(RATE * seconds)
    pcm = bytearray()
    for n in range(samples):
        ramp = min(1.0, n / 720, (samples - 1 - n) / 720)
        value = round(0.10 * max(0.0, ramp) * math.sin(2 * math.pi * 392 * n / RATE) * 32767)
        pcm.extend(struct.pack("<h", value))
    with wave.open(str(target), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(RATE)
        wf.writeframes(bytes(pcm))


def speak(text: str, target: Path, backend: str, max_seconds: int, *, slow: bool = False) -> None:
    if backend == "tone":
        tone(text, target)
        return
    from content_pipeline import speech

    if backend == "windows-sapi":
        from functools import partial

        synthesize = partial(speech._windows_sapi_backend, rate=-2 if slow else 0)
        voice = speech.WINDOWS_MANDARIN_VOICE
    else:
        synthesize, voice = None, VOICE
    speech._generate(text, target, voice, synthesize=synthesize, replace=True, max_seconds=max_seconds)


# ------------------------------------------------------------- the sources


def load_stories(directory: Path = STORY_DIR) -> list[dict]:
    stories = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.story.json"))]
    return sorted(stories, key=kpb2.shelf_key)


def check_story(story: dict) -> None:
    """Script-level checks (the compiler and kpb2.parse repeat the hard ones)."""
    book_id = story["book_id"]
    if not isinstance(book_id, str) or len(book_id) > 63 or not kpb2.BOOK_RE.fullmatch(book_id):
        raise ValueError("invalid story book_id")
    pages = story["pages"]
    if not 5 <= len(pages) <= kpb2.MAX_PAGES:
        raise ValueError(f"{book_id}: a story has 5..{kpb2.MAX_PAGES} pages")
    if not 5 <= len(story["title"]) <= 20:
        raise ValueError("title length")
    revision = story.get("revision", 1)
    if type(revision) is not int or not 1 <= revision <= 65535:
        raise ValueError(f"{book_id}: invalid revision")
    for number, page in enumerate(pages, 1):
        if not page["text"].strip() or len(page["text"]) > 60:
            raise ValueError(f"{book_id} page {number}: text must be 1..60 characters")
        if "narration" in page:
            from content_pipeline.bedtime_audio import check_cues

            check_cues(page["text"], page["narration"])
        if "question" in page:
            question = page["question"]
            options = question["options"]
            keys = [opt["key"] for opt in options]
            for option in options:
                kpb2._check_box(option["x"], option["y"], ICON_SIZE, ICON_SIZE)
            if "answer" in question:
                if question["answer"] not in keys or "like_topic" in question or any("goto" in o for o in options):
                    raise ValueError(f"{book_id} page {number}: invalid comprehension answer")
    if "series" in story:
        series = story["series"]
        kpb2.check_series(story["content_id"], (series["id"], series["index"], series["count"],
                                                series["next_content_id"]))


def build_source(story: dict, out: Path, tts: str, approve: bool = False) -> Path:
    check_story(story)
    out.mkdir(parents=True, exist_ok=True)
    pages = []
    timing = {}
    icons: dict[str, str] = {}
    for number, page in enumerate(story["pages"], 1):
        render_page(page["art"], out / f"page_{number:02d}.png")
        audio = out / f"page_{number:02d}.wav"
        if "narration" in page:
            from content_pipeline.bedtime_audio import render_cues

            timing[str(number)] = render_cues(
                page["text"], page["narration"], audio,
                lambda text, line: speak(text, line, tts, 60, slow=True),
            )
        else:
            speak(page["text"], audio, tts, 60)
        entry = {"number": number, "text": page["text"], "approved": approve,
                 "image": f"page_{number:02d}.png", "image_mode": "grey",
                 "audio": f"page_{number:02d}.wav"}
        if "next" in page:
            entry["next"] = page["next"]
        question = page.get("question")
        if question:
            speak(question["prompt"], out / f"q_{number:02d}.wav", tts, 15)
            options = []
            for k, option in enumerate(question["options"]):
                icon = option["icon"]
                if icon not in icons:
                    render_icon(icon, out / f"icon_{icon}.png")
                    icons[icon] = f"icon_{icon}.png"
                speak(option["label"], out / f"name_{option['key']}_{number:02d}.wav", tts, 5)
                item = {"key": option["key"], "label": option["label"], "icon": icons[icon],
                        "audio": f"name_{option['key']}_{number:02d}.wav",
                        "x": option["x"], "y": option["y"]}
                for extra in ("goto", "like"):
                    if extra in option:
                        item[extra] = option[extra]
                options.append(item)
            q = {"prompt": question["prompt"], "prompt_audio": f"q_{number:02d}.wav",
                 "approved": approve, "options": options}
            for q_extra in ("like_topic", "answer", "voice_answer"):
                if q_extra in question:
                    q[q_extra] = question[q_extra]
            entry["questions"] = [q]
        pages.append(entry)
    book = {"schema_version": 2, "package_type": "book", "book_id": story["book_id"],
            "content_id": story["content_id"], "revision": story.get("revision", 1), "title": story["title"],
            "reviewer": "待成人审核" if not approve else "CI 草稿（未审核）",
            "approved": approve, "pages": pages}
    if "series" in story:
        book["series"] = story["series"]
    (out / "book.json").write_text(json.dumps(book, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    audio_source = "tone_placeholder" if tts == "tone" else f"edge_tts_draft:{VOICE}"
    if tts == "windows-sapi":
        from content_pipeline.speech import WINDOWS_MANDARIN_VOICE

        audio_source = f"windows_sapi_draft:{WINDOWS_MANDARIN_VOICE}"
    if timing:
        from content_pipeline.schema import write_json

        write_json(out / "NARRATION_TIMING.json", {"pages": timing})
    status = {
        "status": "draft", "needs_adult_review": True,
        "images": "procedural_draft_needs_illustrator_polish",
        "audio": audio_source,
        "approved_flags_set": approve,
        "next": "docs/V8_STORY_REVIEW.md 的清单逐项过完，再把 book.json 里的 approved 改成 true",
    }
    (out / "DRAFT_STATUS.json").write_text(json.dumps(status, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
    return out / "book.json"


def build_all(output: Path, tts: str, approve: bool = False) -> list[Path]:
    return [build_source(s, output / s["book_id"], tts, approve) for s in load_stories()]


def pack_drafts(output: Path) -> list[dict]:
    """CI: placeholder audio + approved flags, only to prove the pipeline and
    the story graph compile. The result is NOT a finished book."""
    from tools.story_pack import make_pack

    results = []
    with tempfile.TemporaryDirectory(prefix="tuantuan_") as work:
        for story in load_stories():
            source = build_source(story, Path(work) / story["book_id"], "tone", approve=True)
            target = output / f"{story['book_id']}.kpb"
            results.append(make_pack(source, target, reviewed=True))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    build = sub.add_parser("build")
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--tts", choices=("edge", "windows-sapi", "tone"), default="edge")
    build.add_argument("--story", type=Path, help="Build a single standalone or series story source")
    pack = sub.add_parser("pack-draft")
    pack.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.cmd == "build":
        if args.story:
            story = json.loads(args.story.read_text(encoding="utf-8"))
            paths = [build_source(story, args.output / story["book_id"], args.tts)]
        else:
            paths = build_all(args.output, args.tts)
        for path in paths:
            print("DRAFT_SOURCE", path)
    else:
        for result in pack_drafts(args.output):
            print("DRAFT_PACK_NOT_REVIEWED", result["sha256"], result["package_bytes"])


if __name__ == "__main__":
    main()
