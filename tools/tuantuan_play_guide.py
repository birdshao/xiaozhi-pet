"""Generate Tuantuan's six offline parent-and-child activity cards."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from html import escape
from pathlib import Path


@dataclass(frozen=True)
class Activity:
    slug: str
    name: str
    icon: str
    opening: str
    on_board: str
    together: str


GROUPS = (
    ("动脑", "星星卡", (
        Activity("shapes", "找一样", "三角形",
                 "看看上面是哪一种形状。转一转，找一张同样形状的卡片。",
                 "转拨轮在答案卡之间移动，按下选中的卡。答错时可以再看题图。",
                 "接着《团团的雨天邮局》玩。挑一个杯垫和一个纸圆片，轮流给对方找与它们形状相同的物品。",
                 ),
        Activity("counting", "数一数", "三个圆点",
                 "每指一块积木，就说一个数。数完，找圆点一样多的卡。",
                 "看上方的积木，转拨轮找圆点卡，按下作答。可以先请孩子用手指逐一指出积木。",
                 "接着《数数动物》玩。取三块积木，先排成一列，再摆成一团。让孩子自己数一遍，说说两次有多少块。",
                 ),
        Activity("memory4", "四张记忆翻牌", "四块积木",
                 "我们轮流选一张牌，记住它在哪里。找到两张一样的，就配成一对。",
                 "转拨轮选未翻开的牌，按下翻开。每次看两张。不同的牌停一下会盖回去，找到两对就完成。",
                 "读完《轮到谁推小车？》后，在桌上盖四张纸卡，两张画小车、两张画叶子。孩子选第一张，大人选第二张，然后换谁先选。",
                 ),
        Activity("weather", "天气穿衣", "太阳",
                 "看看图上的天气。你想给团团拿哪样东西？",
                 "看题图是下雨、晴天、下雪，还是表示冷暖的温度计。转拨轮选物品，按下作答。",
                 "接着《我的小花园》玩。一起看窗外，请孩子选一件出门用品。孩子说下雨该带雨衣，也可以聊聊它怎么挡雨。",
                 ),
    )),
    ("体感", "带速度线的小球", (
        Activity("tree", "摇树掉果子", "果树",
                 "让树掉几个果子吧。一个个指着数，数完再选圆点卡。",
                 "大人托稳设备，可以轻摇一次。等摇动的画面也能按一下拨轮出题。果子出现后，转拨轮选圆点卡，按下作答。体感功能需开启。",
                 "接着《我的小花园》玩。大人把 1 到 5 个纸果子放到桌上，孩子一边数一边移动它们，然后换孩子出题。",
                 ),
        Activity("day-night", "白天黑夜", "月亮",
                 "天黑时，让团团面朝下休息。等到天亮的提示，我们再翻回来。",
                 "开启体感。由大人在平稳的软垫上协助翻面，扣下后等天亮提示再翻回。翻早了可以再试。听到的是提示音时，先由大人示范一轮。",
                 "接着《动物怎么睡？》玩。可以用一张画太阳和月亮的双面纸卡，翻到月亮做睡觉动作，翻到太阳伸个懒腰。由孩子来决定什么时候翻牌。",
                 ),
    )),
)


CSS = """
:root{color-scheme:light}
body{margin:0;background:#f6f4eb;color:#253a31;font:16px/1.65 system-ui,sans-serif}
main{max-width:960px;margin:auto;padding:28px 18px 48px}
h1,h2,h3{line-height:1.2;margin:0}h1{font-size:clamp(28px,5vw,44px)}
h2{font-size:clamp(22px,4vw,30px);margin:28px 0 12px}
h3{font-size:21px}p{margin:.5em 0}
a{color:#15523c;text-underline-offset:3px}a:focus-visible{outline:2px solid #8c5900;outline-offset:4px}
nav{display:flex;flex-wrap:wrap;gap:8px 16px;margin:18px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:14px}
article{padding:17px;border:1px solid #d3ddd1;background:#fff;border-radius:11px;scroll-margin-top:14px}
.path{color:#45584b;font-size:14px}
blockquote{margin:12px 0;padding:7px 12px;border-left:3px solid #4b7b5e;background:#eff5ed}
@media print{
  body{background:#fff;font-size:11pt}
  main{padding:0}nav{display:none}
  article{break-inside:avoid;border-color:#aaa}
}
"""


def render() -> str:
    cards = []
    for group, category_icon, activities in GROUPS:
        entries = []
        for game in activities:
            entries.append(
                f'<article id="{game.slug}"><h3>{escape(game.name)}</h3>'
                f'<p class="path">入口　{escape(category_icon)} → {escape(game.icon)}</p>'
                f'<blockquote>{escape(game.opening)}</blockquote>'
                f'<p><strong>板上怎么玩</strong>　{escape(game.on_board)}</p>'
                f'<p><strong>多玩一分钟</strong>　{escape(game.together)}</p></article>'
            )
        cards.append(f'<section><h2>{escape(group)}</h2><div class="grid">{"".join(entries)}</div></section>')
    links = [f'<a href="#{game.slug}">{escape(game.name)}</a>'
             for _, _, activities in GROUPS for game in activities]
    return (
        '<!doctype html><html lang="zh-Hans"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>团团 · 六个亲子共玩</title><style>' + CSS + '</style></head>'
        '<body><main><h1>团团 · 六个亲子共玩</h1>'
        '<p>在团团首页转到游戏，再按下拨轮。在上层菜单选择星星卡或带速度线的小球，'
        '按下进入，转到玩法图标后按下开始。</p>'
        '<p>引语供家长开场。孩子可以随时长按拨轮返回首页，菜单里长按可以返回上一级。</p>'
        '<nav aria-label="玩法目录">' + "".join(links) + '</nav>'
        + "".join(cards) + '</main></body></html>'
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(), encoding="utf-8")


if __name__ == "__main__":
    main()
