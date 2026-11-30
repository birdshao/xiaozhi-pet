"""Prepare the Tuantuan turn-taking story and offline memory activity."""

from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from content_pipeline.audio_qc import analyze_wav
from content_pipeline.bookdash_preview import write_review_zip
from content_pipeline.schema import ContentError, write_json
from tools import tuantuan_series
from tools.story_pack import make_pack
from tools.tuantuan_post_office import (
    BOOK_ATTESTATIONS, TUANTUAN_MASCOT_SVG, _book_candidate, _book_page, _copy_files, _read, _reviewed_book_manifest)


BOOK = "turn_taking_wagon"
CONTENT_ID = 1012
GAMES = Path(__file__).resolve().parents[1] / "curriculum" / "games"
ACTIVITY = GAMES / "turn_taking_wagon.activity.json"
GAME_SCRIPT = GAMES / "turn_taking_wagon.preview.js"
STORY = tuantuan_series.STORY_DIR / "specials" / f"{BOOK}.story.json"


def candidate(stage: Path) -> tuple[dict, dict]:
    return _book_candidate(stage, book_id=BOOK, content_id=CONTENT_ID)


def write_activity(stage: Path, activity: dict, *, test_only: bool) -> None:
    buttons = "".join('<button type="button"><span aria-hidden="true">？</span></button>'
                      for _ in range(4))
    phrases = "".join(
        f'<article><h3>{escape(phrase["label"])}</h3><p>{escape(phrase["text"])}</p>'
        f'<audio controls preload="none" src="voice/{escape(phrase["id"], quote=True)}.wav"></audio></article>'
        for phrase in activity["phrases"]
    )
    title = escape(activity["title"])
    labels = "".join(f' data-{card}="{escape(label, quote=True)}"'
                     for card, label in activity["cards"].items())
    notice = ("二者的音频为工程测试音调。" if test_only else
              "旁白和共玩样音由 Windows 本地合成。")
    (stage / "index.html").write_text(
        '<!doctype html><html lang="zh-Hans"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>轮到谁推小车？ · 成人审阅</title>'
        '<style>body{background:#f5f2e8;color:#19322c;font:17px/1.6 system-ui,sans-serif;margin:0}'
        'main{max-width:48rem;margin:auto;padding:2rem 1rem 3rem}'
        'h1,h2,h3{line-height:1.25}h1{font-size:clamp(1.85rem,6vw,2.7rem);margin:.65rem 0}'
        'section{margin:2rem 0}a{color:#175242}button{font:inherit;cursor:pointer}'
        '#cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.65rem;max-width:20rem}'
        '#cards button{background:#244a3f;color:#fff;border:3px solid #244a3f;border-radius:.6rem;'
        'width:100%;aspect-ratio:1.2;min-height:5rem;font-size:2rem}'
        '#cards [data-state=open],#cards [data-state=paired]{background:#fff;color:#19322c}'
        '#cards [data-state=paired]{border-color:#55754e}#cards img{display:block;margin:auto;'
        'max-width:min(100%,5rem);max-height:5rem;object-fit:contain}'
        ':focus-visible{outline:3px solid #99561d;outline-offset:3px}'
        '#turn-status{min-height:3.3rem;margin-bottom:.35rem}#restart{margin-top:.85rem;'
        'padding:.45rem .8rem;border:1px solid #244a3f;border-radius:.35rem;background:#fff;color:inherit}'
        'audio{width:100%;max-width:22rem}article h3{margin-bottom:.25rem}article p{margin:.25rem 0}'
        '@media(min-width:45rem){.phrases{display:grid;grid-template-columns:repeat(3,1fr);gap:1rem}}</style>'
        f'</head><body><main><div style="display:flex;align-items:center">{TUANTUAN_MASCOT_SVG}<h1>轮到谁推小车？</h1></div>'
        '<p>3–5 岁亲子内容审阅稿。' + notice + '</p>'
        '<p><a href="book/index.html">逐页看图、试听并查看两条路线</a> · '
        '<a href="book/review.template.json">绘本审核模板</a></p>'
        f'<section aria-labelledby="activity-title"><h2 id="activity-title">{title}</h2>'
        '<p>孩子和大人轮流，每人翻两张。找到一对就留在桌上，两张不一样就盖回。'
        '等两张牌停好，换下一位。</p>'
        '<p id="turn-status" role="status" aria-live="polite"></p>'
        f'<div id="cards" role="group" aria-label="四张翻牌"{labels}>{buttons}</div>'
        '<noscript><p>启用 JavaScript 后可以在这里翻牌。</p></noscript>'
        '<button id="restart" type="button">重新摆牌</button>'
        '</section><section><h2>上板一起玩</h2>'
        '<p>从游戏菜单进入「记忆翻牌（4 张）」。拨轮移动，按下翻牌。'
        '板上牌面由固件从内置图案抽取。请各翻两张，等反馈结束，再换另一位拿设备。</p>'
        '<div class="phrases">' + phrases + '</div></section></main>'
        '<script src="memory.js"></script></body></html>',
        encoding="utf-8",
    )


def prepare(output: Path, *, tts: str = "windows-sapi") -> dict:
    if output.exists():
        raise ContentError("use a new turn-taking review directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        stage = Path(temporary) / "theme"
        book_stage = stage / "book"
        tuantuan_series.build_source(_read(STORY), book_stage, tts)
        book, data = candidate(book_stage)
        _book_page(book_stage, book, show_icons=True)
        write_json(book_stage / "candidate.json", data)
        write_json(book_stage / "review.template.json", {
            "status": "review_pending", "reviewer": "", "checked_hash": data["checked_hash"],
            "attestations": dict.fromkeys(BOOK_ATTESTATIONS, False),
        })
        activity = _read(ACTIVITY)
        cards = stage / "cards"
        cards.mkdir()
        for icon in activity["cards"]:
            tuantuan_series.render_icon(icon, cards / f"{icon}.png")
        voice = stage / "voice"
        voice.mkdir()
        for phrase in activity["phrases"]:
            target = voice / f'{phrase["id"]}.wav'
            tuantuan_series.speak(phrase["text"], target, tts, 20)
            analyze_wav(target, max_seconds=20)
        shutil.copyfile(GAME_SCRIPT, stage / "memory.js")
        write_activity(stage, activity, test_only=tts == "tone")
        write_json(stage / "activity.json", activity)
        report = {"status": "review_pending", "content_id": CONTENT_ID, "checked_hash": data["checked_hash"],
                  "story_pages": len(book["pages"]), "activity_clips": len(activity["phrases"]),
                  "board_game": activity["board_game"], "voice_source": data["voice_source"]}
        write_json(stage / "preview-report.json", report)
        stage.rename(output)
    return report


def build(stage: Path, review_file: Path, output: Path) -> dict:
    if output.exists():
        raise ContentError("use a new turn-taking release directory")
    book_stage = stage / "book"
    book, verified = candidate(book_stage)
    book = _reviewed_book_manifest(book_stage, review_file, book, verified)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        source, compiled = Path(temporary) / "source", Path(temporary) / "release"
        _copy_files(book_stage, source, verified["files"])
        if candidate(source)[1] != verified:
            raise ContentError("turn-taking assets changed while copying")
        write_json(source / "book.json", book)
        result = make_pack(source / "book.json", compiled / f"{BOOK}.kpb", reviewed=True)
        compiled.rename(output)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    draft = commands.add_parser("prepare")
    draft.add_argument("--zip", type=Path)
    release = commands.add_parser("build")
    release.add_argument("--stage-dir", type=Path, required=True)
    release.add_argument("--review", type=Path, required=True)
    for command in (draft, release):
        command.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.zip and (args.zip.exists() or args.zip.resolve() == args.output_dir.resolve()):
            raise ContentError("use a new turn-taking ZIP destination")
        report = prepare(args.output_dir)
        if args.zip:
            write_review_zip(args.output_dir, args.zip)
    else:
        report = build(args.stage_dir, args.review, args.output_dir)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
