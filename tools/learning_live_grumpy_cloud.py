"""Stage an illustrated Mandarin adaptation of Book Dash's Grumpy Cloud."""

from __future__ import annotations

import argparse
import hashlib
from html import escape
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from content_pipeline.adapters.common import make_book_draft
from content_pipeline.bookdash_preview import (
    enhance_epaper_illustration, stage_bookdash_preview, write_review_zip)
from content_pipeline.packaging import HEIGHT, WIDTH, _credits_font
from content_pipeline.schema import ContentError, canonical_json, safe_relpath, write_json


PILOTS = Path(__file__).resolve().parents[1] / "curriculum/pilots"
EDITION_FILE = PILOTS / "grumpy_cloud.edition.json"
MEDIA_FILE = PILOTS / "grumpy_cloud.media.json"
BOOK_DASH = "https://bookdash.org/"
LOGO = "wp-content/themes/bd/assets/images/book-dash-logo-md.svg"
MEDIA_LIMIT = 5 * 1024 * 1024


def image_path(number: int) -> str:
    name = f"page{number}-scaled" if number else "cover"
    return f"wp-content/uploads/2024/09/grumpy-cloud_en_{name}.jpg"


def narration(page: dict) -> str:
    if "text" in page:
        return page["text"]
    return "".join(line for card in page["cards"] for line in card["lines"])


def book_draft(edition: dict, media: dict) -> dict:
    snapshot = canonical_json(media)
    digest = hashlib.sha256(snapshot).hexdigest()
    doc = make_book_draft(
        provider="bookdash-images", source_text=snapshot,
        source_item_id="grumpy-cloud/reader-images.json", source_url=edition["source_url"],
        source_ref=digest, item_uid="bookdash:grumpy-cloud:zh-hans:translation",
        title=edition["title"], locale="zh-Hans", content_id=edition["content_id"],
        revision=edition["revision"], skills=edition["skills"], license_id=edition["license_id"],
        license_hint=None, creators=edition["creators"],
        pages=[(narration(page), image_path(page["source_page"])) for page in edition["pages"]],
    )
    doc["source"]["source_files"].extend(
        {"path": path, "sha256": sha256} for path, sha256 in sorted(media.items())
    )
    doc["transformations"] = [{
        "kind": "translation", "source_locale": "en", "target_locale": "zh-Hans",
        "source_digest": digest, "method": "ai_assisted_draft",
        "notes": "使用 Book Dash 在线读本原图，重排中文，增强墨水屏表情轮廓并新增普通话合成旁白。"
                 "保留发发和云的故事情节，结尾改写为接纳不同心情并给自己一点时间。",
    }]
    return doc


def read_media(path: str, expected: str, local: Path | None) -> bytes:
    safe_relpath(path, "Book Dash image")
    if local is None:
        with urlopen(BOOK_DASH + path, timeout=20) as response:
            data = response.read(MEDIA_LIMIT + 1)
    else:
        with (local / Path(path).name).open("rb") as stream:
            data = stream.read(MEDIA_LIMIT + 1)
    if len(data) > MEDIA_LIMIT or hashlib.sha256(data).hexdigest() != expected:
        raise ContentError(f"Grumpy Cloud: source digest changed for {path}")
    return data


def render_cover(source: bytes, logo: bytes, output: Path) -> None:
    import pymupdf
    from PIL import Image, ImageDraw, ImageOps

    canvas = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(canvas)
    with Image.open(BytesIO(source)) as image:
        illustration = image.crop((0, 0, image.width, round(image.height * 0.78)))
        frame = ImageOps.contain(illustration.convert("RGB"), (430, 420),
                                 Image.Resampling.LANCZOS)
    canvas.paste(enhance_epaper_illustration(frame), (350, (HEIGHT - frame.height) // 2))
    draw.text((52, 100), "坏脾气", font=_credits_font(True, 64), fill="black")
    draw.text((52, 185), "云", font=_credits_font(True, 64), fill="black")
    with pymupdf.open(stream=logo, filetype="svg") as logo_doc:
        pixmap = logo_doc[0].get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
        mark = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    canvas.paste(mark, (58, 332))
    canvas.save(output)


def render_spread(source: bytes, cards: list[dict], output: Path) -> None:
    from PIL import Image, ImageDraw

    artwork_height = 400
    with Image.open(BytesIO(source)) as image:
        if image.width != image.height * 2:
            raise ContentError("Grumpy Cloud: expected a 2:1 illustration")
        art = image.convert("RGB").resize((WIDTH, artwork_height), Image.Resampling.LANCZOS)
    art = enhance_epaper_illustration(art)
    draw = ImageDraw.Draw(art)
    font = _credits_font(True, 22)
    line_height = 28
    for card in cards:
        x0, y0, x1, y1 = card["box"]
        lines = card["lines"]
        if not (0 <= x0 < x1 < WIDTH and 0 <= y0 < y1 < artwork_height
                and line_height * len(lines) <= y1 - y0 - 8
                and all(draw.textlength(line, font=font) <= x1 - x0 - 20 for line in lines)):
            raise ContentError(f"Grumpy Cloud: caption exceeds its box in {output.name}")
        draw.rectangle((x0, y0, x1, y1), fill="white")
        first = (y0 + y1 - (len(lines) - 1) * line_height) // 2
        for row, line in enumerate(lines):
            draw.text(((x0 + x1) // 2, first + row * line_height), line,
                      fill="black", font=font, anchor="mm")
    canvas = Image.new("RGB", (WIDTH, HEIGHT), "white")
    canvas.paste(art, (0, (HEIGHT - artwork_height) // 2))
    canvas.save(output)


def write_guide(edition: dict, stage: Path) -> None:
    activities = []
    for activity in edition["activities"]:
        pictures = "".join(f'<img src="preview/page_{page:02d}_grey.png" alt="第 {page} 页">'
                           for page in activity["pages"])
        activities.append(
            f'<article><h2>{escape(activity["title"])}</h2><p>{escape(activity["prompt"])}</p>'
            f'<div class="pictures">{pictures}</div><details><summary>给大人的共读提示</summary>'
            f'<p>{escape(activity["followup"])}</p></details></article>'
        )
    (stage / "开始审阅.html").write_text(
        '<!doctype html><html lang="zh-Hans"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>《坏脾气云》情绪共读</title>'
        '<style>body{font:17px/1.65 system-ui,sans-serif;max-width:900px;margin:28px auto;'
        'padding:0 18px;color:#292629;background:#fff}h1,h2{line-height:1.3}'
        'article{margin:32px 0}.pictures{display:grid;gap:12px;'
        'grid-template-columns:repeat(auto-fit,minmax(220px,1fr))}'
        'img{width:100%;height:auto;border:1px solid #bbb}a{color:#35456b}'
        'details{padding:12px 0}summary{cursor:pointer}</style>'
        '<h1>《坏脾气云》情绪共读</h1>'
        '<p><a href="review/index.html">逐页看图和试听</a> · <a href="review.template.json">成人核对表</a></p>'
        '<p>给 3–5 岁孩子的亲子共读稿。选一个问题停下来聊，听孩子说说自己从哪里看出来的。</p>'
        + "".join(activities) +
        '<h2>原书与署名</h2>'
        '<p>原版由 Book Dash 出版。故事 Oarabetse Ditlhareng，插画 Neil Badenhorst，'
        '设计 Mbali Magubane，编辑 Tiffany Mac Sherry。酷团团内容项目完成 AI 辅助中文改编、'
        '画面重排、灰度轮廓增强及普通话合成配音。样音由 Windows 本地生成。'
        f'<a href="{escape(edition["source_url"], quote=True)}">Book Dash 原书</a> · '
        '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0 许可</a></p></html>',
        encoding="utf-8",
    )


def build_preview(local: Path | None, output: Path) -> dict:
    if output.exists():
        raise ContentError("Grumpy Cloud: use a new output directory")
    edition = json.loads(EDITION_FILE.read_text(encoding="utf-8"))
    media = json.loads(MEDIA_FILE.read_text(encoding="utf-8"))
    doc = book_draft(edition, media)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        work = Path(temporary)
        assets = work / "assets"
        assets.mkdir()
        logo = read_media(LOGO, media[LOGO], local)
        for number, page in enumerate(edition["pages"], start=1):
            path = image_path(page["source_page"])
            source = read_media(path, media[path], local)
            target = assets / f"page_{number:02d}.png"
            if page["source_page"] == 0:
                render_cover(source, logo, target)
            else:
                render_spread(source, page["cards"], target)
        staged, report = stage_bookdash_preview(edition, doc, work)
        write_json(staged / "reader-images.json", media)
        write_guide(edition, staged)
        staged.rename(output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, help="Directory with the pinned original filenames")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args()
    if args.zip and (args.zip.exists() or args.zip.resolve() == args.output_dir.resolve()):
        raise ContentError("Grumpy Cloud: use a new ZIP destination")
    report = build_preview(args.source_dir, args.output_dir)
    if args.zip:
        write_review_zip(args.output_dir, args.zip)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
