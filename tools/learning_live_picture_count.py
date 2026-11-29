"""Stage the Tuantuan picture-counting lesson with offline Mandarin clips."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from content_pipeline.bookdash_preview import write_review_zip
from content_pipeline.game_packaging import stage_game
from content_pipeline.game_review import make_game_review_packet
from content_pipeline.review_templates import make_review_template
from content_pipeline.schema import ContentError, write_json
from content_pipeline.speech import WINDOWS_MANDARIN_VOICE, narrate_game


LESSON = Path(__file__).resolve().parents[1] / "curriculum/games/picture_count.lesson.json"


def copy_firmware_frames(source: Path, stage: Path, count: int) -> None:
    from PIL import Image

    output = stage / "device-preview"
    output.mkdir()
    for number in range(1, count + 1):
        with Image.open(source / f"round-{number}.pbm") as frame:
            if frame.size != (800, 480) or frame.mode != "1":
                raise ContentError(f"unexpected firmware frame for round {number}")
            frame.save(output / f"round-{number:02d}.png")
    frames = "".join(f'<figure><img src="round-{n:02d}.png" alt="第 {n} 题单色图">'
                     f'<figcaption>第 {n} 题</figcaption></figure>' for n in range(1, count + 1))
    (output / "index.html").write_text(
        '<!doctype html><html lang="zh-Hans"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>看图数一数 · 固件画面</title>'
        '<style>body{margin:26px auto;max-width:1120px;padding:0 16px;font:16px/1.55 system-ui}'
        'main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,26rem),1fr));gap:14px}'
        'figure{margin:0}img{display:block;width:100%;border:1px solid #aaa}</style>'
        '<h1>看图数一数 · 固件画面</h1><p>固件在主机上渲染的 800×480 单色图。'
        '图中按原题顺序排列选项，设备开局时会打乱。</p><p><a href="../开始审阅.html">返回审阅</a></p>'
        '<main>' + frames + '</main></html>',
        encoding="utf-8",
    )


def write_guide(stage: Path, *, has_firmware_frames: bool) -> None:
    frames = ('<p><a href="device-preview/index.html">查看 12 张固件渲染画面</a></p>'
              if has_firmware_frames else "")
    (stage / "开始审阅.html").write_text(
        '<!doctype html><html lang="zh-Hans"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>《看图数一数》成人审阅</title>'
        '<style>body{font:17px/1.65 system-ui,sans-serif;max-width:760px;margin:28px auto;'
        'padding:0 18px;color:#23302c;background:#fdfff9}a{color:#265647}h1,h2{line-height:1.3}</style>'
        '<h1>看图数一数</h1><p>3–5 岁成人审阅稿。题干和选项由 Windows 本地普通话语音合成。</p>'
        '<ul><li><a href="review/index.html#round-1">第 1–5 题 · 数积木，找一样多的圆点</a></li>'
        '<li><a href="review/index.html#round-6">第 6–9 题 · 数圆点，找一样多的积木</a></li>'
        '<li><a href="review/index.html#round-10">第 10–12 题 · 听数量，再找图</a></li></ul>'
        + frames +
        '<p><a href="review.template.json">打开审核模板</a></p>'
        '<h2>和孩子一起数</h2>'
        '<p>看图题可以让孩子一边指、一边数，然后找一样多的那张卡。听数题可以先重听一次，再找图。</p>'
        '<p>设备一局抽 3 题，题目和选项顺序会变化。</p></html>',
        encoding="utf-8",
    )


def build_preview(output: Path, frame_dir: Path | None = None) -> dict:
    if output.exists():
        raise ContentError("picture counting needs a new output directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        root = Path(temporary)
        audio = root / "audio"
        manifest = narrate_game(LESSON, audio, voice=WINDOWS_MANDARIN_VOICE,
                                provider="windows-sapi")
        stage = root / "staged"
        stage_game(LESSON, audio / "audio_map.json", stage)
        review = make_game_review_packet(stage)
        make_review_template(stage, kind="game")
        if frame_dir is not None:
            copy_firmware_frames(frame_dir, stage, len(review["rounds"]))
        write_guide(stage, has_firmware_frames=frame_dir is not None)
        write_json(stage / "audio.manifest.json", manifest)
        report = {
            "status": "review_pending", "content_id": review["content_id"],
            "rounds": len(review["rounds"]), "audio_clips": review["unique_audio_clips"],
            "audio_provider": manifest["provider"],
            "firmware_frames": len(review["rounds"]) if frame_dir is not None else 0,
            "checked_hash": review["checked_hash"],
        }
        write_json(stage / "preview-report.json", report)
        stage.rename(output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--frame-dir", type=Path, help="Host-rendered round-N.pbm files")
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args()
    if args.zip and (args.zip.exists() or args.zip.resolve() == args.output_dir.resolve()):
        raise ContentError("use a new picture counting ZIP destination")
    report = build_preview(args.output_dir, args.frame_dir)
    if args.zip:
        write_review_zip(args.output_dir, args.zip)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
