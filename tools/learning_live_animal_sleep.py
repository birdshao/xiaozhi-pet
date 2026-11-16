"""Stage Book Dash's animal-sleep picture book with Chinese narration."""

from __future__ import annotations

import argparse
import hashlib
from html import escape
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from content_pipeline.adapters.common import make_book_draft
from content_pipeline.packaging import HEIGHT, WIDTH, _credits_font, stage_book
from content_pipeline.review_packet import make_review_packet
from content_pipeline.review_templates import make_review_template
from content_pipeline.schema import ContentError, write_json
from content_pipeline.speech import narrate_book


EDITION_FILE = Path(__file__).resolve().parents[1] / "curriculum/pilots/animal_sleep.edition.json"


def image_ref(page: dict) -> str:
    return f"en_english/page_{page['pdf_page']:02d}.jpg"


def narration(page: dict) -> str:
    animal = page.get("animal")
    question = f"{animal}，你怎么睡？" if animal else ""
    return question + "".join(page["lines"])


def book_draft(edition: dict, source_bytes: bytes) -> dict:
    doc = make_book_draft(
        provider="bookdash-pdf", source_text=source_bytes,
        source_item_id=edition["source_item_id"], source_url=edition["source_url"],
        source_ref=edition["source_sha256"], item_uid="bookdash:how-do-you-sleep:zh-hans:translation",
        title=edition["title"], locale="zh-Hans", content_id=edition["content_id"],
        revision=edition["revision"], skills=edition["skills"], license_id=edition["license_id"],
        license_hint=None, creators=edition["creators"],
        pages=[(narration(page), image_ref(page)) for page in edition["pages"]],
    )
    doc["transformations"] = [{
        "kind": "translation", "source_locale": "en", "target_locale": "zh-Hans",
        "source_digest": edition["source_sha256"], "method": "ai_assisted_draft",
        "notes": "中文睡前改编。保留由普拉看向窗外到入睡的原书页序，"
                 "把部分回答改成画面观察，收窄飞行睡眠和章鱼变色的表述。"
                 "使用 PDF 内嵌无字图层，重排画面并添加中文和合成旁白。",
    }]
    return doc


def extract_art(pdf, number: int) -> bytes:
    images = pdf[number - 1].get_images()
    if len(images) != 1 or images[0][2] < 1000 or images[0][3] < 500:
        raise ContentError(f"Animal Sleep: no single full illustration on PDF page {number}")
    return pdf.extract_image(images[0][0])["image"]


def render_page(artwork: bytes, page: dict, logo, output: Path) -> None:
    from PIL import Image, ImageDraw, ImageOps

    canvas = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(canvas)
    with Image.open(BytesIO(artwork)) as original:
        art = original.convert("RGB")
    if page["pdf_page"] == 1:
        cover = art.crop((art.width // 2, 0, art.width, art.height))
        canvas.paste(ImageOps.contain(cover, (435, 435), Image.Resampling.LANCZOS), (350, 22))
        draw.text((52, 115), "动物", fill="black", font=_credits_font(True, 60))
        draw.text((52, 192), "怎么睡？", fill="black", font=_credits_font(True, 60))
        canvas.paste(logo, (60, 340))
    else:
        canvas.paste(art.resize((WIDTH, 400), Image.Resampling.LANCZOS), (0, 0))
        draw.line((0, 400, WIDTH, 400), fill="black", width=2)
        for index, line in enumerate(page["lines"]):
            y = 440 if len(page["lines"]) == 1 else 424 + index * 32
            draw.text((WIDTH // 2, y), line, font=_credits_font(True, 29),
                      fill="black", anchor="mm")
        if page.get("animal"):
            x, y = page["bubble"]
            draw.rounded_rectangle((x - 78, y - 48, x + 78, y + 48), radius=14, fill="white")
            font = _credits_font(True, 30)
            draw.text((x, y - 19), page["animal"] + "，", font=font, fill="black", anchor="mm")
            draw.text((x, y + 18), "你怎么睡？", font=font, fill="black", anchor="mm")
    canvas.save(output, format="PNG")


def write_guide(edition: dict, stage: Path) -> None:
    activities = "".join(
        f'<article><h2>{escape(activity["title"])}</h2>'
        f'<p>{escape(activity["prompt"])}</p>'
        f'<img src="preview/page_{activity["page"]:02d}_grey.png" '
        f'alt="共读提示对应的第 {activity["page"]} 页"></article>'
        for activity in edition["activities"]
    )
    research = "".join(
        f'<li><a href="{escape(source["url"], quote=True)}">{escape(source["title"])}</a></li>'
        for source in edition["science_sources"]
    )
    (stage / "开始审阅.html").write_text(
        '<!doctype html><html lang="zh-Hans"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>《动物怎么睡？》睡前共读</title>'
        '<style>body{font:17px/1.65 system-ui,sans-serif;max-width:800px;margin:28px auto;'
        'padding:0 18px;color:#252525;background:#fff}img{width:100%;height:auto;border:1px solid #ccc}'
        'article{margin:28px 0}a{color:#244765}h1{line-height:1.3}</style>'
        '<h1>《动物怎么睡？》睡前共读</h1>'
        '<p><a href="review/index.html">逐页看画面、听中文旁白</a> · '
        '<a href="review.template.json">成人核对表</a></p>'
        '<p>给 3–5 岁孩子的共读稿。挑一个提示，给孩子一点时间看图或回应。'
        '最后可以一起跟普拉说晚安。</p>' + activities +
        '<h2>原书与署名</h2>'
        '<p>原版由 Book Dash 出版。文字及编辑 Diane Awerbuck，插画 Alex Latimer，'
        '设计 Georgia Demertzis。酷团团内容项目完成 AI 辅助中文改编、电子纸重排及合成中文配音。'
        f'<a href="{escape(edition["source_url"], quote=True)}">Book Dash 原书</a> · '
        f'<a href="{escape(edition["download_url"], quote=True)}">所用电子书镜像</a> · '
        '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0 许可</a></p>'
        '<h2>成人核对用参考</h2>'
        '<p>原书用角色对话讲动物睡觉。中文旁白按研究收窄飞行睡眠、章鱼变色两处措辞，'
        '其余主要描述插画里的动作和位置。</p><ul>' + research + '</ul></html>',
        encoding="utf-8",
    )


def build_preview(source: Path, output: Path) -> dict:
    import pymupdf
    from PIL import Image

    if output.exists():
        raise ContentError("Animal Sleep: use a new output directory")
    edition = json.loads(EDITION_FILE.read_text(encoding="utf-8"))
    source_bytes = source.read_bytes()
    if hashlib.sha256(source_bytes).hexdigest() != edition["source_sha256"]:
        raise ContentError("Animal Sleep: source PDF digest changed")

    doc = book_draft(edition, source_bytes)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        root = Path(temporary)
        assets = root / "assets"
        assets.mkdir()
        lcir = root / "draft.json"
        mapping = {}
        with pymupdf.open(stream=source_bytes, filetype="pdf") as pdf:
            if len(pdf) != edition["source_pdf_pages"]:
                raise ContentError("Animal Sleep: source PDF page count changed")
            # Reuse the Book Dash mark as printed on the original credits page.
            pixmap = pdf[3].get_pixmap(matrix=pymupdf.Matrix(3, 3),
                                       clip=pymupdf.Rect(56, 56, 114, 86))
            logo = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            for number, page in enumerate(edition["pages"], start=1):
                artwork = extract_art(pdf, page["pdf_page"])
                doc["source"]["source_files"].append({
                    "path": image_ref(page), "sha256": hashlib.sha256(artwork).hexdigest(),
                })
                image = f"page_{number:02d}.png"
                render_page(artwork, page, logo, assets / image)
                mapping[str(number)] = {"image": image, "audio": f"audio/page_{number:02d}.wav"}
        write_json(lcir, doc)
        audio = narrate_book(lcir, assets, voice=edition["voice"])
        map_path = assets / "assets.json"
        write_json(map_path, {"schema_version": 1, "pages": mapping})
        staged = root / "staged"
        candidate = stage_book(lcir, map_path, staged)
        make_review_packet(staged)
        make_review_template(staged, kind="book")
        write_guide(edition, staged)
        write_json(staged / "edition.json", edition)
        write_json(staged / "audio.manifest.json", audio)
        report = {
            "status": "review_pending",
            "content_id": edition["content_id"],
            "checked_hash": candidate["checked_hash"],
            "story_spreads": len(edition["pages"]) - 1,
            "narration_clips": len(audio["audio"]),
            "preview_frames": len(candidate["preview_files"]),
        }
        write_json(staged / "preview-report.json", report)
        staged.rename(output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-pdf", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args()
    if args.zip and (args.zip.exists() or args.zip.resolve() == args.output_dir.resolve()):
        raise ContentError("Animal Sleep: use a new ZIP destination")
    report = build_preview(args.source_pdf, args.output_dir)
    if args.zip:
        files = sorted(file for file in args.output_dir.rglob("*") if file.is_file())
        args.zip.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.zip.parent) as temporary:
            candidate = Path(temporary) / args.zip.name
            with ZipFile(candidate, "x", compression=ZIP_DEFLATED) as archive:
                for file in files:
                    archive.write(file, file.relative_to(args.output_dir).as_posix())
            candidate.rename(args.zip)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
