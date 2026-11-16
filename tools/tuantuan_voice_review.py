"""Build an offline adult-audition bundle for Tuantuan's interaction scripts."""

from __future__ import annotations

import argparse
import hashlib
from html import escape
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from content_pipeline.audio_qc import analyze_wav
from content_pipeline.bookdash_preview import write_review_zip
from content_pipeline.schema import ContentError, canonical_json, write_json
from content_pipeline.speech import WINDOWS_MANDARIN_VOICE, _generate, _windows_sapi_game_clip


SOURCE = Path(__file__).resolve().parents[1] / "curriculum/voice/tuantuan_content_pilot.draft.json"


def read_script(source: bytes) -> dict:
    script = json.loads(source)
    if (not isinstance(script, dict) or script.get("status") != "draft"
            or script.get("locale") != "zh-Hans"):
        raise ContentError("interaction voice review expects a zh-Hans draft")
    scenes = script.get("scenes")
    if not isinstance(scenes, list) or len(scenes) != 6:
        raise ContentError("interaction voice review expects six draft scenes")
    for scene in scenes:
        if not isinstance(scene, dict):
            raise ContentError("interaction voice review expects a scene name and four lines")
        lines = scene.get("lines")
        label = scene.get("scene")
        if (not isinstance(label, str) or not label.strip()
                or not isinstance(lines, list) or len(lines) != 4
                or any(not isinstance(line, str) or not line.strip() for line in lines)):
            raise ContentError("interaction voice review expects a scene name and four lines")
    return script


def write_review(stage: Path, manifest: dict) -> None:
    sections = []
    for first in range(0, len(manifest["clips"]), 4):
        clips = manifest["clips"][first:first + 4]
        rows = []
        for clip in clips:
            warning = (
                f'<p class="note">技术提示：{escape("、".join(clip["quality"]["warnings"]))}</p>'
                if clip["quality"]["warnings"] else ""
            )
            rows.append(
                f'<article><p>{clip["number"]:02d}　{escape(clip["text"])}</p>'
                f'<audio controls preload="none" src="{clip["path"]}" '
                f'aria-label="试听第 {clip["number"]} 句"></audio>{warning}</article>'
            )
        scene = escape(clips[0]["scene"])
        sections.append(f'<section><h2>{scene}</h2>{"".join(rows)}</section>')
    (stage / "开始审阅.html").write_text(
        '<!doctype html><html lang="zh-Hans"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>团团互动语音 · 逐句审阅</title>'
        '<style>body{font:17px/1.6 system-ui,sans-serif;max-width:720px;margin:24px auto;'
        'padding:0 16px;color:#203431;background:#fbfdf9}a{color:#21584f}'
        'section{border-top:1px solid #b3cbc5;padding-top:10px;margin-top:26px}'
        'article{border-bottom:1px solid #dee8e3;padding:0 0 10px}'
        'article p{margin-bottom:7px}audio{display:block;width:min(330px,100%)}'
        'code{overflow-wrap:anywhere}.note{font-size:.9em}</style>'
        '<h1>团团互动语音 · 逐句审阅</h1>'
        '<p>24 句 Windows 本地普通话合成样音。请逐句核对读法、音量、语气和触发场景。</p>'
        '<p><a href="review.template.json">打开审核模板</a> · '
        '<a href="audio.manifest.json">打开音频清单</a></p>'
        + "".join(sections) +
        '<section><h2>审阅记录</h2><p>候选指纹</p><p><code>'
        + manifest["checked_hash"] + '</code></p></section></html>',
        encoding="utf-8",
    )


def build_preview(output: Path) -> dict:
    if output.exists():
        raise ContentError("interaction voice review needs a new output directory")
    source = SOURCE.read_bytes()
    script = read_script(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "staged"
        clips = []
        for scene in script["scenes"]:
            for text in scene["lines"]:
                number = len(clips) + 1
                path = f"audio/line-{number:02d}.wav"
                target = stage / path
                digest = _generate(text, target, WINDOWS_MANDARIN_VOICE,
                                   synthesize=_windows_sapi_game_clip, replace=False, max_seconds=10)
                quality = analyze_wav(target, max_seconds=10)
                if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                    raise ContentError(f"interaction clip {number} changed before export")
                clips.append({"number": number, "scene": scene["scene"], "text": text,
                              "path": path, "sha256": digest, "quality": quality})
        manifest = {
            "schema": "TUANTUAN_VOICE_REVIEW1",
            "status": "review_pending",
            "locale": script["locale"],
            "provider": "windows-sapi",
            "voice": WINDOWS_MANDARIN_VOICE,
            "source": SOURCE.name,
            "source_sha256": hashlib.sha256(source).hexdigest(),
            "clips": clips,
        }
        manifest["checked_hash"] = hashlib.sha256(canonical_json(manifest)).hexdigest()
        write_json(stage / "audio.manifest.json", manifest)
        write_json(stage / "review.template.json", {
            "status": "review_pending",
            "reviewer": "",
            "checked_hash": manifest["checked_hash"],
            "clips": [{"number": clip["number"], "approved": False, "notes": ""}
                      for clip in clips],
            "voice_terms_cleared": False,
        })
        (stage / SOURCE.name).write_bytes(source)
        write_review(stage, manifest)
        stage.rename(output)
    return {
        "status": manifest["status"], "scenes": len(script["scenes"]), "clips": len(clips),
        "checked_hash": manifest["checked_hash"],
        "technical_warnings": sum(bool(clip["quality"]["warnings"]) for clip in clips),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args()
    if args.zip and (args.zip.exists() or args.zip.resolve() == args.output_dir.resolve()):
        raise ContentError("interaction voice review needs a new ZIP destination")
    report = build_preview(args.output_dir)
    if args.zip:
        write_review_zip(args.output_dir, args.zip)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
