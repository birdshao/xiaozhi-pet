"""Read-only, browser-based adult review for preschool KPG1 lessons.

The visual symbols here are deliberately schematic and are NOT ESP32 screenshots.
All audio references point to local staged WAVs; no network code, scoring,
submission, self-approval or public upload is contained in this file.
"""
from __future__ import annotations

from html import escape
import json
from pathlib import Path

from content_pipeline.game_lessons import validate_lesson, audio_key
from content_pipeline.audio_qc import analyze_wav
from content_pipeline.game_packaging import _manifest, MAX_GAME_WAV
from content_pipeline.schema import ContentError, canonical_json, write_json
from content_pipeline.packaging import _hash, _asset, _sha_file
from tools.game_pack import SIZED_ART

GAME_ICONS = {
    "match_shape": "认形状", "count": "数数", "big_small": "比较大小", "animal_sound": "听声找动物",
}
SKILL_ICONS = {
    "math.shapes_basic": "认识图形与配对",
    "math.count_1_5": "数数与数量对应",
    "math.size_compare": "比较大小",
    "math.more_less": "多一个与少一个",
    "science.animal_sounds": "听声找动物",
    "science.animal_habits": "动物特征与生活习性",
    "social.daily_habits": "规律作息与卫生礼貌",
}
SESSION_CUES = {
    "right": "答对任一道题",
    "try_again": "答错且本题还能重试",
    "reveal": "重试用完并显示答案",
    "bye": "完成一局、主动退出或闲置超时",
    "completed": "试点课程完成后显示再玩和回家图卡",
}
ANIMAL_DRAWINGS = {
    "cat": '<path d="M32 36 L30 12 L52 28 Q60 25 68 28 L90 12 L88 36 Q103 69 60 71 Q17 69 32 36Z"/><path d="M33 51 L14 46 M33 57 L15 61 M87 51 L106 46 M87 57 L105 61"/><circle cx="47" cy="45" r="2"/><circle cx="73" cy="45" r="2"/>',
    "dog": '<ellipse cx="60" cy="42" rx="26" ry="27"/><ellipse cx="31" cy="39" rx="11" ry="22"/><ellipse cx="89" cy="39" rx="11" ry="22"/><circle cx="49" cy="38" r="2"/><circle cx="71" cy="38" r="2"/><ellipse cx="60" cy="51" rx="7" ry="4"/>',
    "bird": '<path d="M31 45 L12 35 L27 58 Q43 75 69 60 Q81 54 82 40 Q102 36 103 31 L89 26 Q83 13 71 18 Q62 20 59 35 Q43 34 31 45Z"/><path d="M39 44 Q53 62 68 45"/><circle cx="78" cy="27" r="2"/>',
    "fish": '<ellipse cx="58" cy="40" rx="32" ry="20"/><path d="M84 35 L106 19 L105 60 L84 45 M50 23 Q63 39 50 58"/><circle cx="39" cy="37" r="2"/>',
}


def _schematic(art: str) -> str:
    """Small original SVG diagrams for review only; not device GameArt pixels."""
    first = '<svg viewBox="0 0 120 80" width="130" height="87" role="img" aria-label="' + escape(art, quote=True) + '" xmlns="http://www.w3.org/2000/svg">'
    last = '</svg>'
    stroke = 'stroke="#252525" stroke-width="3" fill="none"'
    scale = 1
    if art in SIZED_ART:
        art, size = art.rsplit("_", 1)
        scale = {"small": 0.6, "medium": 0.8, "large": 1}[size]
    if art == "circle":
        shape = f'<circle cx="60" cy="40" r="28" {stroke}/>'
    elif art == "square":
        shape = f'<rect x="32" y="12" width="56" height="56" {stroke}/>'
    elif art == "triangle":
        shape = f'<polygon points="60,8 96,68 24,68" {stroke}/>'
    elif art == "star":
        shape = f'<polygon points="60,7 73,30 101,33 80,51 87,75 60,61 33,75 40,51 19,33 47,30" {stroke}/>'
    elif art == "heart":
        shape = f'<path d="M60 68 C18 43 20 15 41 15 C52 15 58 22 60 26 C70 8 96 12 99 31 C101 49 83 59 60 68Z" {stroke}/>'
    elif art.startswith("dots") and art[4:].isdigit():
        count = int(art[4:])
        if not 1 <= count <= 5:
            raise ContentError("review: unsupported dot count")
        positions = [(22+18*i, 40) for i in range(count)]
        shape = ''.join(f'<circle cx="{x}" cy="{y}" r="7" fill="#252525"/>' for x,y in positions)
    elif art.startswith("blocks") and art[6:].isdigit():
        count = int(art[6:])
        if not 1 <= count <= 5:
            raise ContentError("review: unsupported block count")
        shape = ''.join(f'<rect x="{12+i*21}" y="28" width="18" height="22" {stroke}/>' for i in range(count))
    elif art == "ball_big":
        shape = f'<circle cx="60" cy="40" r="33" {stroke}/>'
    elif art == "ball_small":
        shape = f'<circle cx="60" cy="40" r="16" {stroke}/>'
    elif art == "listen":
        shape = '<text x="60" y="46" fill="#252525" font-size="22" text-anchor="middle">♫</text>'
    elif art in ANIMAL_DRAWINGS:
        shape = f'<g {stroke}>{ANIMAL_DRAWINGS[art]}</g>'
    else:
        raise ContentError("review: unsupported GameArt for math lesson")
    if scale != 1:
        shape = f'<g transform="translate(60 40) scale({scale}) translate(-60 -40)">{shape}</g>'
    return first + shape + last


def _validated(stage: Path) -> tuple[dict, dict, dict]:
    candidate = json.loads((stage / "candidate.json").read_text(encoding="utf-8"))
    current = _manifest(stage)
    current["checked_hash"] = _hash(canonical_json(current))
    if candidate != current:
        raise ContentError("game review: staged WAVs or JSON changed after staging")
    lesson = validate_lesson(json.loads((stage / "lesson.json").read_text(encoding="utf-8")))
    game = json.loads((stage / "game.json").read_text(encoding="utf-8"))
    if game.get("approved") is not False or any(
            r.get("approved") is not False for r in game["rounds"]):
        raise ContentError("game review: expected unapproved draft game")
    if len(game["rounds"]) != len(lesson["rounds"]):
        raise ContentError("game review: original and staged rounds differ")
    return candidate, lesson, game


def _audio_metrics(stage: Path, rel: str, spoken: str) -> dict:
    wav = _asset(stage, rel, max_size=MAX_GAME_WAV)
    quality = analyze_wav(wav, max_seconds=10)
    return {
        "path": rel, "spoken_text": spoken, "duration_ms": quality["duration_ms"],
        "sha256": _sha_file(wav, MAX_GAME_WAV), "quality": quality,
    }


def make_game_review_packet(stage_dir: Path) -> dict:
    """Prepare local HTML + duration/sha checks; never change approval state."""
    stage = Path(stage_dir)
    candidate, lesson, game = _validated(stage)
    output = stage / "review"
    output.mkdir(parents=True, exist_ok=True)
    attributes = json.loads((stage / "attribution.json").read_text(encoding="utf-8"))
    is_test = attributes.get("audio_test_only") is True
    rows = []
    pages = []

    for i, (source, item) in enumerate(zip(lesson["rounds"], game["rounds"]), 1):
        if source["kind"] != item["kind"] or source["answer"] != item["answer"] \
                or source["prompt"] != item["prompt"] or \
                source["question_art"] != item["question_art"] or \
                [(o["art"], o["label"]) for o in source["options"]] != \
                [(o["art"], o["label"]) for o in item["options"]]:
            raise ContentError(f"game review: round {i} does not match the original draft")
        clips = [(item["prompt_audio"], source["prompt"])]
        for opt in item["options"]:
            clips.append((opt["audio"], opt["label"]))
        metrics = []
        for rel, spoken in clips:
            expected = f"clips/{audio_key(spoken)}.wav"
            if rel != expected:
                raise ContentError(f"game review: round {i} has incorrect speech mapping")
            metrics.append(_audio_metrics(stage, rel, spoken))
        rows.append({
            "round": i, "kind": source["kind"], "skill": source["skill"],
            "prompt": source["prompt"],
            "answer_art": source["answer"],
            "answer_label": next(o["label"] for o in source["options"]
                                  if o["art"] == source["answer"]),
            "audio": metrics,
        })
        options = []
        for n, opt in enumerate(item["options"], 1):
            match = opt["art"] == item["answer"]
            options.append(
                '<div class="option"><div>' + _schematic(opt["art"]) + '</div>'
                '<div>' + escape(opt["label"]) + ' (' + escape(opt["art"]) + ')</div>'
                '<div><audio controls preload="none" src="../' +
                escape(opt["audio"], quote=True) + '"></audio></div>' +
                ('<strong>✓ 正确选项（仅审核者可见）</strong>' if match else '') +
                '</div>')
        pages.append(
            '<section id="round-' + str(i) + '"><h2>第 ' + str(i) + ' 题 · ' +
            escape(SKILL_ICONS.get(source["skill"], GAME_ICONS[source["kind"]])) + '</h2>' +
            '<div class="hint">教学目标：' + escape(source["skill"]) + '</div>'
            '<div class="question">' + _schematic(source["question_art"]) +
            '<div><strong>' + escape(item["prompt"]) +
            '</strong><audio controls preload="none" src="../' +
            escape(item["prompt_audio"], quote=True) + '"></audio></div></div>' +
            '<div class="options">' + ''.join(options) + '</div></section>')
    opening_note = ""
    if "guidance" in lesson:
        opening_note = (
            '<section id="lesson-opening"><h2>开场教学引导语</h2><p>'
            + escape(lesson["guidance"]["opening"]) + '</p></section>'
        )
    session_clips = []
    for slot, rel in game.get("session_audio", {}).items():
        spoken = attributes["session_audio"]["clips"][slot]["spoken_text"]
        clip = _audio_metrics(stage, rel, spoken)
        trigger = ("试点课程中途退出或闲置超时"
                   if slot == "bye" and "completed" in game["session_audio"]
                   else SESSION_CUES[slot])
        session_clips.append({**clip, "slot": slot, "trigger": trigger})
    session_html = ""
    if session_clips:
        session_html = ('<section id="session-audio"><h2>全局游戏反馈语音</h2>'
                        '<p>同一题包的全部题目共用这些提示。请试听每句并核对播放场景。</p>' +
                        ''.join('<article><h3>' + escape(clip["trigger"]) + '</h3><p>'
                                + escape(clip["spoken_text"]) +
                                '</p><audio controls preload="none" src="../'
                                + escape(clip["path"], quote=True) + '"></audio></article>'
                                for clip in session_clips) + '</section>')
    all_clips = {clip["path"]: clip for row in rows for clip in row["audio"]}
    all_clips.update((clip["path"], clip) for clip in session_clips)
    warning_clips = {
        path: clip["quality"]["warnings"]
        for path, clip in all_clips.items()
        if clip["quality"]["warnings"]
    }
    warning_list = ('<ul class="clipwarnings">' + ''.join(
        '<li><code>' + escape(path) + '</code> “' + escape(all_clips[path]["spoken_text"]) +
        '”：' + escape('、'.join(flags)) + '</li>'
        for path, flags in sorted(warning_clips.items())) + '</ul>'
        if warning_clips else '')
    title = escape(lesson["title"])
    recordings = lesson["source"].get("recordings", {})
    credits = ""
    if recordings:
        credits = "<p>动物原声来源</p><ul>" + "".join(
            '<li><a href="' + escape(record["source_page"], quote=True) + '">' +
            escape(art) + "</a> · " + escape(record["author"]) + " · " +
            escape(record["license"]) + "</li>" for art, record in sorted(recordings.items())
        ) + "</ul>"
    html = (
        '<!doctype html><html lang="zh-Hans"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{title} · 待审核</title>'
        '<style>body{font:16px/1.6 system-ui,sans-serif;max-width:1050px;margin:24px auto;padding:0 14px}'
        'section{border-top:2px solid #ccc;margin-top:24px;padding-top:16px}.hint{color:#555}'
        '.warning{padding:16px;background:#eee;border:2px solid #444;overflow-wrap:anywhere}'
        '.question{display:flex;flex-wrap:wrap;gap:20px;align-items:center}.question audio{display:block;width:280px;max-width:100%}'
        '.options{display:flex;gap:12px;flex-wrap:wrap;margin-top:14px}'
        '.option{border:1px solid #aaa;padding:10px;min-width:170px;flex:1}'
        '.option audio{width:100%;max-width:240px}strong{display:block}</style></head><body>'
        f'<h1>{title} · {len(rows)} 道题 · 待审核</h1><div class="warning">'
        '<strong>NOT APPROVED / 未审核</strong>'
        '<p>本页面是成人用审核界面：正确答案会直接显示，请勿当成孩子的游戏界面。</p>'
        '<p>插图仅是原创矢量示意，并非固件内置 GameArt 的实际像素，必须另做实机验证。</p>'
        '<p>' + ('这些音频是合成测试音调，不是真人/中文朗读。' if is_test else
                 '这些中文合成语音尚未经真人完整试听与审核。') + '</p>'
        '<p>声音技术警告片段：' + str(len(warning_clips)) +
        ' / ' + str(len(all_clips)) +
        '（低音量、削波、长静音等指标只供参考，仍须逐句试听）。</p>'
        + warning_list +
        '<p>候选哈希：<code>' + candidate["checked_hash"] + '</code></p></div>' + credits
        + opening_note + session_html + ''.join(pages) + '</body></html>')
    (output / "index.html").write_text(html, encoding="utf-8")
    report = {
        "schema_version": "GAMEREVIEW1",
        "status": "test_only" if is_test else "unreviewed",
        "lesson_uid": lesson["lesson_uid"],
        "content_id": lesson["content_id"],
        "checked_hash": candidate["checked_hash"],
        "rounds": rows,
        "unique_audio_clips": len(all_clips),
        "technical_warnings": warning_clips,
        "total_audio_ms": sum(clip["duration_ms"] for clip in all_clips.values()),
        "warning": "Illustrations are schematic, not device screenshots. NOT APPROVED.",
    }
    if session_clips:
        report["session_audio"] = session_clips
    write_json(output / "review-summary.json", report)
    return report
