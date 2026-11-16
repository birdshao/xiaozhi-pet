"""Prepare or publish a reviewed Tuantuan bedtime story."""

from __future__ import annotations

import argparse
from array import array
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from content_pipeline.audio_qc import analyze_wav
from content_pipeline.bedtime_audio import RATE, read_pcm, silence, write_pcm
from content_pipeline.bookdash_preview import write_review_zip
from content_pipeline.packaging import _write_epaper_previews
from content_pipeline.schema import ContentError, write_json
from tools.story_pack import make_pack
from tools.tuantuan_post_office import BOOK_ATTESTATIONS, _book_candidate, _copy_files, _html, _read


BOOK = "tuantuan_sleep"
CONTENT_ID = 1003
TIMING = "NARRATION_TIMING.json"
CONTINUOUS = "睡前连听.wav"
# Mirrors BookReader::kBedtimePauseMs. The last page audio ends naturally here.
PAGE_PAUSE_MS = 2500
SOUND_LABEL = {"water": "轻水滴", "purr": "轻呼噜"}


def candidate(stage: Path) -> tuple[dict, dict]:
    return _book_candidate(stage, book_id=BOOK, content_id=CONTENT_ID, extra_files=(TIMING,))


def audio_tag(file: str) -> str:
    return f'<audio controls preload="none" src="{escape(file, quote=True)}"></audio>'


def render_review(stage: Path, book: dict, voice_source: str) -> dict:
    from PIL import Image

    timing = _read(stage / TIMING)["pages"]
    sections = []
    continuous = array("h")
    durations = []
    for page in book["pages"]:
        number = page["number"]
        cues = timing[str(number)]
        qc = analyze_wav(stage / page["audio"])
        if (not cues or cues[-1]["end_ms"] != qc["duration_ms"]
                or "".join(cue.get("text", "") for cue in cues) != page["text"]):
            raise ContentError(f"page {number}: timing does not describe the staged audio")
        durations.append(qc["duration_ms"])
        if continuous:
            continuous.extend(silence(PAGE_PAUSE_MS))
        continuous.extend(read_pcm(stage / page["audio"]))
        _write_epaper_previews(stage, page["image"], number)
        preview = stage / "preview"
        with Image.open(preview / f"page_{number:02d}_grey.png") as image:
            # Matches firmware BedtimeTone: 0/1 -> 1, 2/3 -> 2.
            image.point([85 if level < 128 else 170 for level in range(256)]).save(
                preview / f"page_{number:02d}_bedtime.png")
        figures = "".join(
            f'<figure><img src="preview/page_{number:02d}_{mode}.png" alt="{label}">'
            f'<figcaption>{label}</figcaption></figure>'
            for mode, label in (("bedtime", "睡前低对比"), ("grey", "普通四灰"), ("mono", "黑白回退"))
        )
        cue_items = []
        for cue in cues:
            label = cue.get("text") or SOUND_LABEL.get(cue.get("sound")) or f"停 {cue['pause_ms']} 毫秒"
            cue_items.append(f'<li>{cue["start_ms"] / 1000:.2f} 秒 · {escape(label)}</li>')
        questions = []
        for question in page.get("questions", []):
            options = "".join(
                f'<figure><img style="max-width:96px" src="{escape(option["icon"], quote=True)}" alt="">'
                f'<figcaption>{escape(option["label"])}</figcaption>{audio_tag(option["audio"])}</figure>'
                for option in question["options"]
            )
            questions.append(
                f'<details><summary>普通阅读的玩具喜好互动</summary><p>{escape(question["prompt"])}</p>'
                f'{audio_tag(question["prompt_audio"])}<div>{options}</div><p>两项都可选。</p></details>'
            )
        sections.append(
            f'<section><h2>第 {number} 页</h2><div>{figures}</div><p>{escape(page["text"])}</p>'
            f'{audio_tag(page["audio"])}<details><summary>起音、停顿和声音</summary>'
            f'<ol>{"".join(cue_items)}</ol></details>{"".join(questions)}</section>'
        )
    write_pcm(stage / CONTINUOUS, continuous)
    notice = ("本包含测试音调，仅供工程验证。" if voice_source == "tone_placeholder"
              else "普通话样音由 Windows 本地合成，水滴和呼噜为项目合成音效。")
    _html(
        stage / "开始审阅.html", "《团团睡觉啦》睡前审阅",
        f'<p>{notice} 供成人审阅。<a href="review.template.json">打开审核模板</a></p>'
        '<h2>睡前连听</h2><p>按页播放，中间留 2.5 秒。第三页只听故事，普通阅读的互动可以在下面单独试听。</p>'
        + audio_tag(CONTINUOUS) +
        '<p>读到晚安后就可以结束这一轮。孩子想跟着说晚安时，给他一点时间。</p>'
        + "".join(sections),
    )
    return {"pages": len(durations), "page_audio_ms": durations,
            "continuous_ms": round(len(continuous) * 1000 / RATE), "pause_between_pages_ms": PAGE_PAUSE_MS}


def prepare(book_dir: Path, output: Path) -> dict:
    if output.exists():
        raise ContentError("use a new bedtime review directory")
    _, expected = candidate(book_dir)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "review"
        _copy_files(book_dir, stage, expected["files"])
        book, verified = candidate(stage)
        if verified != expected:
            raise ContentError("bedtime assets changed while copying")
        report = render_review(stage, book, verified["voice_source"])
        write_json(stage / "candidate.json", verified)
        write_json(stage / "review.template.json", {
            "status": "review_pending", "reviewer": "", "checked_hash": verified["checked_hash"],
            "attestations": dict.fromkeys(BOOK_ATTESTATIONS, False),
        })
        report.update(status="review_pending", checked_hash=verified["checked_hash"],
                      content_id=book["content_id"], revision=book["revision"])
        write_json(stage / "preview-report.json", report)
        stage.rename(output)
    return report


def build(stage: Path, review_file: Path, output: Path) -> dict:
    if output.exists():
        raise ContentError("use a new bedtime release directory")
    book, verified = candidate(stage)
    review = _read(review_file)
    name = review.get("reviewer", "")
    if (verified != _read(stage / "candidate.json") or review.get("status") != "reviewed"
            or review.get("checked_hash") != verified["checked_hash"]
            or not isinstance(name, str) or not 1 <= len(name.strip()) <= 40
            or review.get("attestations") != dict.fromkeys(BOOK_ATTESTATIONS, True)):
        raise ContentError("bedtime book requires a complete adult review of the current candidate")
    if verified["voice_source"] == "tone_placeholder":
        raise ContentError("bedtime test tones cannot be packaged as reviewed")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        source, compiled = Path(tmp) / "source", Path(tmp) / "release"
        _copy_files(stage, source, verified["files"])
        if candidate(source)[1] != verified:
            raise ContentError("bedtime assets changed while copying")
        book.update(approved=True, reviewer=name.strip(), checked_hash=verified["checked_hash"])
        for page in book["pages"]:
            page["approved"] = True
            for question in page.get("questions", []):
                question["approved"] = True
        write_json(source / "book.json", book)
        result = make_pack(source / "book.json", compiled / f"{BOOK}.kpb", reviewed=True)
        compiled.rename(output)
    return result


def main() -> None:
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    draft = commands.add_parser("prepare")
    draft.add_argument("--book-dir", type=Path, required=True)
    draft.add_argument("--zip", type=Path)
    release = commands.add_parser("build")
    release.add_argument("--stage-dir", type=Path, required=True)
    release.add_argument("--review", type=Path, required=True)
    for command in (draft, release):
        command.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.zip and (args.zip.exists() or args.zip.resolve() == args.output_dir.resolve()):
            raise ContentError("use a new bedtime ZIP destination")
        report = prepare(args.book_dir, args.output_dir)
        if args.zip:
            write_review_zip(args.output_dir, args.zip)
    else:
        report = build(args.stage_dir, args.review, args.output_dir)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
