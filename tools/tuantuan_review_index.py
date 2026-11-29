"""Verify the delivered Tuantuan review bundles and build their local index."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from html import escape
import json
from pathlib import Path, PurePosixPath
import re
from urllib.parse import quote
from zipfile import ZipFile


INDEX = "团团首批-审核与免拔卡总览.html"
CURRICULUM_INDEX_HTML = "团团课程与绘本全量审核目录.html"
CURRICULUM_INDEX_JSON = "curriculum-review-index.json"
ROOT = Path(__file__).resolve().parents[1]
MERGED = "团团内容审阅包-v3"
POST = "雨天邮局主题-逐页逐题审阅包"
PLAY = "轮到谁推小车-绘本与亲子翻牌审阅包"
COURSE_FEEDBACK = "团团三门课-反馈语音审阅包"
COURSE_RESULT_REVIEW = "团团三门课-结算语音审阅包"
COURSE_DIRS = {20021: "post_office", 20022: "animal_listen", 20023: "picture_count"}
PLAY_GUIDE = "团团六个现有玩法-亲子共玩.html"
GAME_CHECK_LABELS = {
    "educational_accuracy": "逐题核对知识与数量",
    "answer_uniqueness": "确认每题只有一个正确答案",
    "audio": "试听题干、选项和反馈语音",
    "age_safety": "确认用词、画面和玩法适合幼儿",
    "source": "核对录音、图标及所用素材的来源",
    "voice_terms_cleared": "确认配音可用于预定的使用和分发方式",
}


@dataclass(frozen=True)
class Entry:
    title: str
    kind: str
    bundle: str
    review_page: str
    metadata: str
    content_id: int | None = None
    note: str = ""


ENTRIES = (
    Entry("团团的雨天邮局", "book", POST, "book/index.html", "book/book.json", 1011,
          "按第 2 页的两项选择各读一遍，再试听读到合流时的过渡。"),
    Entry("小猫，快回来！", "book", MERGED, "bookdash/review/index.html",
          "bookdash/book.json", 1301, "核对 Book Dash 署名、改编说明和样音许可。"),
    Entry("数数动物", "book", MERGED, "counting-animals/review/index.html",
          "counting-animals/book.json", 18127, "试听普通话原声，并核对第 1–3 页的可数对象。"),
    Entry("动物怎么睡？", "book", "动物怎么睡-睡前共读审阅包", "开始审阅.html",
          "book.json", 1302, "试听各页旁白，检查署名页和睡前共读提示。"),
    Entry("我的小花园", "book", "我的小花园-看图共读审阅包", "开始审阅.html",
          "book.json", 1303, "检查种子、水滴和植物在不同灰度下的轮廓。"),
    Entry("坏脾气云", "book", "坏脾气云-情绪共读审阅包", "开始审阅.html",
          "book.json", 1304, "核对表情、情绪用词和结尾的共读提示。"),
    Entry("团团睡觉啦", "book", "团团睡觉啦-睡前连听审阅包", "开始审阅.html",
          "book.json", 1003, "连听一遍，重点看停顿、声效和普通阅读的第 3 页互动。"),
    Entry("轮到谁推小车？", "book", PLAY, "book/index.html", "book/book.json", 1012,
          "第 2 页可走两条路线，第 7 页合流。包内另有小车和叶子的离线试玩。"),
    Entry("邮局卡片", "game", POST, "game/review/index.html", "game/game.json", 20021,
          "试听题干和图卡名称，检查大小题的语音是否提前透露答案。"),
    Entry("听声找动物", "game", MERGED, "animal-sounds/review/index.html",
          "animal-sounds/game.json", 20022, "核对猫、狗、麻雀的原声、图卡和答案。"),
    Entry("看图数一数", "game", "看图数一数-逐题审阅包", "开始审阅.html",
          "game.json", 20023, "分组试听积木找圆点、圆点找积木、听数量找图。"),
    Entry("团团互动语音", "voice", "团团互动语音-逐句审阅包", "开始审阅.html",
          "audio.manifest.json", note="逐句检查读法、音量、音源使用条件和适用场景。"),
)


def check_bundle(root: Path, bundle: str) -> dict[str, bytes]:
    """Read and CRC-check members and verify any published loose copy."""
    archive_path = root / (bundle + ".zip")
    loose = root / bundle
    with ZipFile(archive_path) as archive:
        files = {}
        names = set()
        for item in archive.infolist():
            if item.is_dir():
                continue
            path = PurePosixPath(item.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in item.filename or item.filename in names:
                raise ValueError(f"{archive_path}: invalid or repeated archive member {item.filename}")
            names.add(item.filename)
            data = archive.read(item)
            if loose.is_dir() and (loose / item.filename).read_bytes() != data:
                raise ValueError(f"{loose}: loose copy differs at {item.filename}")
            if path.suffix in (".json", ".html"):
                files[item.filename] = data
    return files


def inspect(root: Path) -> list[dict]:
    entries = ENTRIES
    if (root / (COURSE_FEEDBACK + ".zip")).is_file():
        entries = tuple(
            replace(item, bundle=COURSE_FEEDBACK,
                    review_page=f"{COURSE_DIRS[item.content_id]}/review/index.html",
                    metadata=f"{COURSE_DIRS[item.content_id]}/game.json",
                    note=item.note + " 请一并试听题目前的游戏反馈语音。")
            if item.kind == "game" else item
            for item in entries
        )
    bundles = {name: check_bundle(root, name) for name in dict.fromkeys(item.bundle for item in entries)}
    rows = []
    for item in entries:
        files = bundles[item.bundle]
        metadata_path = PurePosixPath(item.metadata)
        template_path = str(metadata_path.with_name("review.template.json"))
        metadata = json.loads(files[item.metadata])
        template = json.loads(files[template_path])
        if item.review_page not in files:
            raise ValueError(f"{item.bundle}: missing review page for {item.title}")
        checked_hash = template["checked_hash"]
        if not re.fullmatch(r"[0-9a-f]{64}", checked_hash):
            raise ValueError(f"{item.title}: malformed candidate fingerprint")
        if item.kind == "voice":
            candidate = metadata
            count = len(metadata["clips"])
            pending = (metadata["status"] == "review_pending"
                       and template["voice_terms_cleared"] is False
                       and len(template["clips"]) == count
                       and all(clip["approved"] is False for clip in template["clips"]))
            unit = "段"
        else:
            candidate = json.loads(files[str(metadata_path.with_name("candidate.json"))])
            members = metadata["pages" if item.kind == "book" else "rounds"]
            count = len(members)
            if metadata["title"] != item.title or metadata["content_id"] != item.content_id:
                raise ValueError(f"{item.title}: review identity mismatch")
            checks = template["attestations"]
            pending = (metadata["approved"] is False and bool(checks)
                       and all(value is False for value in checks.values()))
            unit = "页" if item.kind == "book" else "题"
        if (not pending or template["reviewer"] != "" or template["status"] != "review_pending"
                or candidate["checked_hash"] != checked_hash):
            raise ValueError(f"{item.title}: expected a matching pending review template")
        rows.append({"item": item, "count": count, "unit": unit,
                     "hash": checked_hash, "template": template_path,
                     "checks": list(template["attestations"]) if item.kind == "game" else [],
                     "loose": (root / item.bundle).is_dir()})
    return rows


def link(path: str, label: str) -> str:
    return f'<a href="{quote(path)}">{escape(label)}</a>'


def card(row: dict) -> str:
    item = row["item"]
    archive = link(item.bundle + ".zip", "下载审阅 ZIP")
    if row["loose"]:
        actions = [
            link(f"{item.bundle}/{item.review_page}", "打开审阅"),
            link(f"{item.bundle}/{row['template']}", "审核模板"),
            archive,
        ]
        if item.bundle == PLAY:
            actions.insert(1, link(f"{item.bundle}/index.html", "亲子翻牌试玩"))
    else:
        actions = [link(item.bundle + ".zip", f"下载 {item.bundle}.zip")]
    location = (
        ""
        if row["loose"]
        else f"<p class=\"location\">解压后打开 <code>{escape(item.review_page)}</code></p>"
             f"<p class=\"location\">审核模板 <code>{escape(row['template'])}</code></p>"
    )
    identity = f" · ID {item.content_id}" if item.content_id is not None else ""
    return (
        f"<article><h3>{escape(item.title)}</h3><p class=\"meta\">{row['count']} {row['unit']}"
        f"{identity} · 待成人审核</p><p>{escape(item.note)}</p>"
        f"<div class=\"actions\">{''.join(actions)}</div>{location}"
        f"<details><summary>候选指纹</summary><code>{row['hash']}</code></details></article>"
    )


def course_review_forms(rows: list[dict]) -> str:
    forms = []
    for row in rows:
        item = row["item"]
        if item.kind != "game" or item.bundle != COURSE_FEEDBACK:
            continue
        course = COURSE_DIRS[item.content_id]
        review = link(f"{item.bundle}/{item.review_page}", "打开本课试听") if row["loose"] else ""
        checks = "".join(
            f'<label><input type="checkbox" name="{escape(key, quote=True)}" required> '
            f'{escape(GAME_CHECK_LABELS[key])}</label>'
            for key in GAME_CHECK_LABELS if key in row["checks"]
        )
        if set(row["checks"]) != set(GAME_CHECK_LABELS):
            raise ValueError(f"{item.title}: unexpected course review checklist")
        forms.append(
            f'<details class="review-form"><summary>{escape(item.title)}</summary>{review}'
            f'<form data-course="{course}" data-fingerprint="{row["hash"]}">'
            '<label>审核人 <input name="reviewer" autocomplete="off" required maxlength="40"></label>'
            f'<fieldset><legend>完成后勾选每一项</legend>{checks}</fieldset>'
            f'<button type="submit">下载 {course}.json</button>'
            '<p class="review-status" role="status"></p></form></details>'
        )
    if not forms:
        return ""
    return (
        '<section id="course-review"><h2>保存三套课程的审核记录</h2>'
        '<div class="flow"><p>请完成逐题试听和检查。每门课填写审核人并勾选已核对的项目，'
        '再下载该课的记录。把三份 JSON 存到同一个文件夹，方便一次构建。</p>'
        '<noscript><p>浏览器脚本已停用，可以直接下载各课的审核模板并填写。</p></noscript>'
        + "".join(forms) + '</div></section>'
        r"""
<script>
for (const form of document.querySelectorAll("form[data-course]")) {
  const reviewer = form.elements.namedItem("reviewer");
  const status = form.querySelector(".review-status");
  reviewer.addEventListener("input", () => reviewer.setCustomValidity(""));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    status.textContent = "";
    const checks = [...form.querySelectorAll('input[type="checkbox"]')];
    const name = reviewer.value.trim();
    if (!name) {
      reviewer.setCustomValidity("请输入审核人姓名。");
      reviewer.reportValidity();
      return;
    }
    if (!form.reportValidity() || checks.some((input) => !input.checked)) return;
    const review = {
      status: "reviewed",
      reviewer: name,
      checked_hash: form.dataset.fingerprint,
      attestations: Object.fromEntries(checks.map((input) => [input.name, input.checked])),
    };
    const file = form.dataset.course + ".json";
    const href = URL.createObjectURL(new Blob([JSON.stringify(review, null, 2) + "\n"],
                                              {type: "application/json"}));
    const link = document.createElement("a");
    link.href = href;
    link.download = file;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
    status.textContent = "已生成 " + file + "，请查看浏览器下载。";
  });
}
</script>
"""
    )


def build(root: Path) -> dict:
    rows = inspect(root)
    forms = course_review_forms(rows)
    guide = link(PLAY_GUIDE, "六个亲子共玩") if (root / PLAY_GUIDE).is_file() else ""
    result_review = f"{COURSE_RESULT_REVIEW}/开始审阅.html"
    result_link = link(result_review, "试听结算语音版") if (root / result_review).is_file() else ""
    form_link = '<a href="#course-review">填写课程审核</a>' if forms else ""
    groups = []
    for key, title in (("book", "绘本"), ("game", "题包"), ("voice", "互动语音")):
        cards = [card(row) for row in rows if row["item"].kind == key]
        groups.append(f'<section id="{key}"><h2>{title}</h2><div class="grid">{"".join(cards)}</div></section>')
    markup = """<!doctype html>
<html lang="zh-Hans"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>团团首批 · 审核与免拔卡总览</title><style>
:root{color-scheme:light}body{font:16px/1.6 system-ui,sans-serif;margin:0;background:#f6f7ef;color:#20332b}
main{max-width:1120px;margin:auto;padding:32px 18px 52px}h1,h2,h3{line-height:1.22;margin:.2em 0}
h1{font-size:clamp(28px,5vw,46px)}h2{margin:26px 0 14px}h3{font-size:19px}
p{margin:.55em 0}.nav,.actions{display:flex;flex-wrap:wrap;gap:9px 14px}.nav{margin:18px 0}
a{color:#185b44}a:focus-visible,summary:focus-visible{outline:2px solid #976002;outline-offset:3px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,245px),1fr));gap:12px}
article,.flow{background:#fff;border:1px solid #d7dfd2;border-radius:12px;padding:15px;min-width:0}
.meta,.location,details{color:#405b4c;font-size:14px}details{margin-top:12px}
code{overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#edf2e8;padding:12px;border-radius:7px}
li{margin-bottom:8px}
.review-form{font-size:16px;border-top:1px solid #d7dfd2;padding:10px 0}
.review-form form{margin-top:12px}.review-form label{display:block;margin:.4em 0}
.review-form input[name=reviewer]{font:inherit;width:min(100%,240px);box-sizing:border-box}
.review-form fieldset{margin:12px 0;min-width:0;border:1px solid #d7dfd2}
.review-form button{font:inherit;color:#fff;background:#185b44;border:0;border-radius:5px;padding:7px 12px}
</style></head><body><main><header><h1>团团首批审核</h1>
<p>8 本绘本、3 套题包和 24 条互动语音都可试听。包内审核模板均待成人填写。</p>
<nav class="nav" aria-label="内容导航"><a href="#book">绘本</a><a href="#game">题包</a>
<a href="#voice">互动语音</a>""" + guide + form_link + result_link + """<a href="#usb">免拔卡安装</a></nav></header>
""" + "".join(groups) + forms + """
<section id="usb"><h2>审核完成后免拔卡安装</h2><div class="flow">
<ol>
<li>成人核对试听、画面、玩法和音源使用条件。三套课程可一次构建。绘本沿用对应的单本打包流程。</li>
<li>设备保留 FAT32 TF 卡并使用带批量安装功能的固件。关闭占用同一串口的监视器，以实际端口替换示例里的 <code>COM10</code>。将三份正式题包和各自的 <code>.manifest.json</code> 放在一起。</li>
</ol>
<pre><code>python -m tools.tuantuan_course_release --stage-dir review-pack --review-dir adult-reviews --output-dir releases
python -m tools.tuantuan_usb_update --port COM10 probe
python -m tools.tuantuan_usb_update --port COM10 upload path/to/reviewed-book.kpb
python -m tools.tuantuan_usb_update batch --dry-run releases/post_office.kpg releases/animal_listen.kpg releases/picture_count.kpg
python -m tools.tuantuan_usb_update --port COM10 batch releases/post_office.kpg releases/animal_listen.kpg releases/picture_count.kpg</code></pre>
<p>批量安装会核对卡上的三个目标，再写入缺少的题包。遇到同名异内容会保留原文件并停止。连接中断后可以重跑，已核对的包会跳过。</p>
<p>USB <code>select</code> 设置下次开机的常规问答包。带课程页的固件在重启后显示通过校验的试点课程，从游戏的双卡片图标进入。绘本上传后重新打开书架。正式内容待上板验收，选课后核对串口的 <code>PET_GAME_START</code> 与题包 ID，再检查墨水屏、拨轮和扬声器，最后断网复测。</p>
</div></section></main></body></html>
"""
    (root / INDEX).write_text(markup, encoding="utf-8")
    return {"index": str((root / INDEX).resolve()), "entries": len(rows),
            "archives": len({row["item"].bundle for row in rows}),
            "direct_review_links": sum(row["loose"] for row in rows),
            "pending_review_templates": len(rows)}


def build_curriculum_catalog(output_dir: Path, *, curriculum_root: Path | None = None) -> dict:
    """Validate all draft lessons, Tuantuan stories, skills and courses; emit review index."""
    import hashlib
    from content_pipeline.catalog import load_course, load_skills
    from content_pipeline.game_lessons import audio_script, validate_lesson
    from content_pipeline.schema import ContentError, write_json
    from tools import kpb2, tuantuan_series

    curriculum = Path(curriculum_root) if curriculum_root is not None else (ROOT / "curriculum")
    output_dir = Path(output_dir)
    skills_path = curriculum / "skills.v1.json"
    skills = load_skills(skills_path)

    courses_summary = []
    for course_path in sorted((curriculum / "courses").glob("*.json")):
        course = load_course(course_path, skills)
        courses_summary.append({
            "file": f"courses/{course_path.name}",
            "course_id": course["course_id"],
            "title": course["title"],
            "unit_count": len(course["units"]),
            "units": [
                {"unit_id": u["unit_id"], "name": u["name"], "skill_id": u["skill_id"],
                 "items": u["items"]}
                for u in course["units"]
            ],
        })

    seen_ids: dict[int, str] = {}
    lessons_summary = []
    for lesson_path in sorted((curriculum / "games").glob("*.lesson.json")):
        raw_bytes = lesson_path.read_bytes()
        lesson = validate_lesson(json.loads(raw_bytes.decode("utf-8")))
        cid = lesson["content_id"]
        if cid in seen_ids:
            raise ContentError(f"duplicate content_id {cid}: {lesson_path.name} vs {seen_ids[cid]}")
        seen_ids[cid] = lesson_path.name
        script = audio_script(lesson)
        guidance = lesson.get("guidance", {})
        lesson_skills = sorted({r["skill"] for r in lesson["rounds"]})
        if not set(lesson_skills) <= skills:
            raise ContentError(f"{lesson_path.name}: references unregistered skill")
        lessons_summary.append({
            "file": f"games/{lesson_path.name}",
            "lesson_uid": lesson["lesson_uid"],
            "game_id": lesson["game_id"],
            "content_id": cid,
            "title": lesson["title"],
            "rounds": len(lesson["rounds"]),
            "speech_clips": len(script["clips"]),
            "has_guidance": bool(guidance),
            "session_slots": sorted(k for k in guidance if k != "opening"),
            "skills": lesson_skills,
            "review_status": lesson["review"]["status"],
            "approved": False,
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
        })
    lessons_summary.sort(key=lambda item: item["content_id"])

    story_files = [
        *sorted((curriculum / "stories" / "tuantuan").glob("*.story.json")),
        *sorted((curriculum / "stories" / "tuantuan" / "specials").glob("*.story.json")),
    ]
    stories_summary = []
    for story_path in story_files:
        raw_bytes = story_path.read_bytes()
        story = json.loads(raw_bytes.decode("utf-8"))
        if story.get("status") != "draft":
            raise ContentError(f"{story_path.name}: expected draft status before adult review")
        tuantuan_series.check_story(story)
        cid = story["content_id"]
        if cid in seen_ids:
            raise ContentError(f"duplicate content_id {cid}: {story_path.name} vs {seen_ids[cid]}")
        seen_ids[cid] = story_path.name
        pages = story["pages"]
        questions = [p["question"] for p in pages if "question" in p]
        branching = any("goto" in opt for q in questions for opt in q["options"])
        comprehension = sum(1 for q in questions if "answer" in q)
        like_questions = sum(1 for q in questions if "like_topic" in q)
        series = story.get("series")
        rel = story_path.relative_to(curriculum).as_posix()
        stories_summary.append({
            "file": rel,
            "book_id": story["book_id"],
            "content_id": cid,
            "title": story["title"],
            "pages": len(pages),
            "question_count": len(questions),
            "branching": branching,
            "comprehension_questions": comprehension,
            "like_questions": like_questions,
            "has_narration_cues": any("narration" in p for p in pages),
            "bedtime_b4_ready": len(questions) == 0 and not branching and len(pages) <= 8,
            "series": series,
            "status": story["status"],
            "approved": False,
            "note": story.get("note", ""),
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
        })
    stories_summary.sort(key=lambda s: kpb2.shelf_key(s))

    catalog = {
        "schema": "TUANTUAN_CURRICULUM_CATALOG1",
        "status": "draft_pending_adult_review",
        "approved": False,
        "skills_count": len(skills),
        "lesson_count": len(lessons_summary),
        "story_count": len(stories_summary),
        "course_count": len(courses_summary),
        "lessons": lessons_summary,
        "stories": stories_summary,
        "courses": courses_summary,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / CURRICULUM_INDEX_JSON, catalog)

    lesson_cards = []
    for item in lessons_summary:
        guidance_badge = " · 含开场与五槽反馈引导语" if item["has_guidance"] else " · 基础题库"
        lesson_cards.append(
            f'<article><h3>{escape(item["title"])}</h3>'
            f'<p class="meta">ID {item["content_id"]} · <code>{escape(item["game_id"])}.kpg</code>'
            f' · {item["rounds"]} 题 / {item["speech_clips"]} 条题卡语音{guidance_badge}</p>'
            f'<p>技能：{escape(", ".join(item["skills"]))} · 状态：待成人审核（<code>approved=false</code>）</p>'
            f'<details><summary>源文件与指纹</summary><code>{escape(item["file"])} · {item["sha256"]}</code></details>'
            f'</article>'
        )

    story_cards = []
    for item in stories_summary:
        tags = []
        if item["series"]:
            s = item["series"]
            tags.append(f'第 {s["id"]} 季 {s["index"]}/{s["count"]}')
        else:
            tags.append("独立单本")
        if item["branching"]:
            tags.append("分支选路")
        if item["comprehension_questions"]:
            tags.append(f'{item["comprehension_questions"]} 道理解/数数题')
        if item["like_questions"]:
            tags.append("喜好互动")
        if item["bedtime_b4_ready"]:
            tags.append("B4 睡前仪式优选（无题轻柔）")
        story_cards.append(
            f'<article><h3>《{escape(item["title"])}》</h3>'
            f'<p class="meta">ID {item["content_id"]} · <code>{escape(item["book_id"])}.kpb</code>'
            f' · {item["pages"]} 页 · {" · ".join(tags)}</p>'
            f'<p>{escape(item["note"] or "待成人逐页看图与试听审核。")}</p>'
            f'<details><summary>源文件与指纹</summary><code>{escape(item["file"])} · {item["sha256"]}</code></details>'
            f'</article>'
        )

    course_cards = [
        f'<article><h3>{escape(c["title"])}</h3>'
        f'<p class="meta"><code>{escape(c["course_id"])}</code> · {c["unit_count"]} 个教学单元</p>'
        f'<p>文件：<code>{escape(c["file"])}</code></p></article>'
        for c in courses_summary
    ]

    html = (
        '<!doctype html><html lang="zh-Hans"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>团团课程与绘本全量审核目录</title><style>'
        ':root{color-scheme:light}body{font:16px/1.6 system-ui,sans-serif;margin:0;background:#f6f7ef;color:#20332b}'
        'main{max-width:1120px;margin:auto;padding:32px 18px 52px}h1,h2,h3{line-height:1.25;margin:.25em 0}'
        'h2{margin:28px 0 12px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:12px}'
        'article{background:#fff;border:1px solid #d7dfd2;border-radius:12px;padding:15px}'
        '.meta,details{color:#405b4c;font-size:14px}details{margin-top:10px}code{overflow-wrap:anywhere}'
        'pre{white-space:pre-wrap;background:#edf2e8;padding:12px;border-radius:8px}</style></head><body><main>'
        f'<h1>团团课程与绘本全量审核目录</h1>'
        f'<p>共 {len(lessons_summary)} 门 3–5 岁启蒙学习课程（KPG1）、{len(stories_summary)} 本原创团团中文绘本（KPB2）'
        f'与 {len(courses_summary)} 套课程编排方案。全部源稿默认保持 <code>approved=false</code>，须经成人试听与画面核验后方可签审发布。</p>'
        f'<section id="lessons"><h2>启蒙学习课程（{len(lessons_summary)} 门 KPG1）</h2>'
        f'<div class="grid">{"".join(lesson_cards)}</div></section>'
        f'<section id="stories"><h2>原创团团系列与专题绘本（{len(stories_summary)} 本 KPB2）</h2>'
        f'<div class="grid">{"".join(story_cards)}</div></section>'
        f'<section id="courses"><h2>课程编排方案（{len(courses_summary)} 套 COURSE1）</h2>'
        f'<div class="grid">{"".join(course_cards)}</div></section>'
        '<section id="commands"><h2>一键草稿验证与台架测试卡构建</h2>'
        '<pre><code>python -m tools.tuantuan_series pack-draft --output build/tuantuan-books\n'
        'python -m tools.tuantuan_pilot_card --output-dir build/pilot-card\n'
        'python -m tools.tuantuan_review_index --curriculum-catalog build/review-catalog</code></pre>'
        '</section></main></body></html>\n'
    )
    (output_dir / CURRICULUM_INDEX_HTML).write_text(html, encoding="utf-8")
    return {
        "index": str((output_dir / CURRICULUM_INDEX_HTML).resolve()),
        "manifest": str((output_dir / CURRICULUM_INDEX_JSON).resolve()),
        "lesson_count": len(lessons_summary),
        "story_count": len(stories_summary),
        "course_count": len(courses_summary),
        "approved": False,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--outputs", type=Path,
                       help="Directory containing the existing review ZIPs")
    group.add_argument("--curriculum-catalog", type=Path,
                       help="Output directory for the full curriculum & story review index")
    args = parser.parse_args(argv)
    if args.curriculum_catalog is not None:
        print(json.dumps(build_curriculum_catalog(args.curriculum_catalog), ensure_ascii=False))
    else:
        print(json.dumps(build(args.outputs), ensure_ascii=False))


if __name__ == "__main__":
    main()
