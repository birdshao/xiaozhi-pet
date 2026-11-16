"""Stage Book Dash's wordless My Little Garden with Chinese reading guidance."""

from __future__ import annotations

import argparse
import hashlib
from html import escape
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from content_pipeline.adapters.common import make_book_draft
from content_pipeline.bookdash_pdf import stage_pdf_book, write_review_zip
from content_pipeline.packaging import HEIGHT, WIDTH, _credits_font
from content_pipeline.schema import ContentError


EDITION_FILE = Path(__file__).resolve().parents[1] / "curriculum/pilots/little_garden.edition.json"


def book_draft(edition: dict, source: bytes) -> dict:
    doc = make_book_draft(
        provider="bookdash-pdf", source_text=source,
        source_item_id=edition["source_item_id"], source_url=edition["source_url"],
        source_ref=edition["source_sha256"], item_uid="bookdash:my-little-garden:zh-hans:guidance",
        title=edition["title"], locale="zh-Hans", content_id=edition["content_id"],
        revision=edition["revision"], skills=edition["skills"], license_id=edition["license_id"],
        license_hint=None, creators=edition["creators"],
        pages=[(page["guidance"], f"{edition['source_item_id']}/pages/{page['pdf_page']:02d}")
               for page in edition["pages"]],
    )
    doc["transformations"] = [{
        "kind": "reading_guidance", "source_locale": "zxx", "target_locale": "zh-Hans",
        "source_digest": edition["source_sha256"], "method": "ai_assisted_draft",
        "notes": "保留十二个无字故事跨页。重排中文封面，缩放原插画并增强墨水屏轮廓，"
                 "为 3–5 岁共读新增中文观察提示和合成语音。正文插图内无新增文字。",
    }]
    return doc


def render_pdf_page(page, *, width: int, clip=None):
    import pymupdf
    from PIL import Image

    scale = width / (clip.width if clip is not None else page.rect.width)
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip, alpha=False)
    return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


def render_cover(pdf, output: Path) -> None:
    import pymupdf
    from PIL import Image, ImageDraw, ImageOps

    canvas = Image.new("RGB", (WIDTH, HEIGHT), "white")
    draw = ImageDraw.Draw(canvas)
    art = render_pdf_page(pdf[0], width=440, clip=pymupdf.Rect(94, 169, 479, 449))
    cover = ImageOps.contain(art, (440, 420), Image.Resampling.LANCZOS)
    canvas.paste(cover, (340, (HEIGHT - cover.height) // 2))
    draw.text((52, 108), "我的", font=_credits_font(True, 64), fill="black")
    draw.text((52, 188), "小花园", font=_credits_font(True, 64), fill="black")
    logo = render_pdf_page(pdf[3], width=155, clip=pymupdf.Rect(56, 56, 114, 86))
    canvas.paste(logo, (58, 336))
    canvas.save(output)


def render_spread(page, output: Path) -> None:
    from PIL import Image, ImageChops, ImageFilter, ImageOps

    artwork = render_pdf_page(page, width=WIDTH)
    # Similar greys can hide boundaries between differently coloured objects.
    # Preserve strong boundaries from each RGB channel before KPB2 quantization.
    edges = Image.new("L", artwork.size)
    for channel in artwork.filter(ImageFilter.GaussianBlur(0.4)).split():
        detail = ImageChops.difference(channel, channel.filter(ImageFilter.GaussianBlur(1.6)))
        edges = ImageChops.lighter(edges, detail)
    visible_edges = edges.point(lambda value: min(100, max(0, (value - 3) * 4)))
    grey = ImageOps.autocontrast(ImageOps.grayscale(artwork), cutoff=0.6)
    enhanced = ImageChops.subtract(grey, visible_edges)
    frame = ImageOps.pad(enhanced, (WIDTH, HEIGHT), method=Image.Resampling.LANCZOS, color=255)
    frame.save(output)


def write_guide(edition: dict, stage: Path) -> None:
    activities = "".join(
        f'<article><h2>{escape(activity["title"])}</h2><p>{escape(activity["prompt"])}</p>'
        f'<img src="preview/page_{activity["page"]:02d}_grey.png" alt="第 {activity["page"]} 页">'
        '</article>'
        for activity in edition["activities"]
    )
    cards = "".join(
        f'<figure><img src="preview/page_{card["page"]:02d}_grey.png" '
        f'alt="{escape(card["caption"], quote=True)}"><figcaption>{escape(card["caption"])}</figcaption></figure>'
        for card in edition["sequence"]
    )
    (stage / "开始审阅.html").write_text(
        '<!doctype html><html lang="zh-Hans"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>《我的小花园》看图共读</title>'
        '<style>body{font:17px/1.65 system-ui,sans-serif;max-width:900px;margin:28px auto;'
        'padding:0 18px;color:#242822;background:#fff}h1,h2{line-height:1.3}article{margin:30px 0}'
        'img{display:block;width:100%;height:auto;border:1px solid #b4b9b2}a{color:#315637}'
        '.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:14px}'
        'figure{margin:0}figcaption{padding:6px 0}details{margin:14px 0;padding:10px;background:#f0f2ef}'
        'summary{cursor:pointer}</style>'
        '<h1>《我的小花园》看图共读</h1>'
        '<p><a href="review/index.html">逐页看图和试听</a> · <a href="review.template.json">成人核对表</a></p>'
        '<p>适合 3–5 岁亲子共读。先给孩子一点时间找画面里的细节，'
        '听听他想怎么讲，再按需播放中文导读。</p>' + activities +
        '<section><h2>把三幅图排出先后</h2>'
        '<p>请孩子指一指出现在最前面的画，再挑出接下来的一幅。'
        '一起用「先、然后、最后」把这段故事说出来。</p><div class="cards">' + cards +
        '</div><details><summary>查看参考顺序</summary>'
        '<p>丙 → 甲 → 乙。先在泥土里挖坑种下种子，然后浇水，最后看到长成的花园。</p>'
        '</details></section>'
        '<h2>原书与署名</h2>'
        '<p>原版由 Book Dash 出版。故事 Bridget Krone，插画 Megan Lötter，设计 Sarah Slater，'
        '编辑 Glynis Lloyd。酷团团内容项目完成 AI 辅助中文导读、电子纸重排与轮廓增强。'
        '样音为 Windows 本地合成的普通话。'
        f'<a href="{escape(edition["source_url"], quote=True)}">Book Dash 原书</a> · '
        f'<a href="{escape(edition["download_url"], quote=True)}">所用电子书镜像</a> · '
        '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0 许可</a> · '
        '<a href="https://bookdash.org/book-dash-wordless-books/">Book Dash 无字书共读资料</a></p></html>',
        encoding="utf-8",
    )


def build_preview(source: Path, output: Path) -> dict:
    import pymupdf

    if output.exists():
        raise ContentError("Little Garden: use a new output directory")
    edition = json.loads(EDITION_FILE.read_text(encoding="utf-8"))
    source_bytes = source.read_bytes()
    if hashlib.sha256(source_bytes).hexdigest() != edition["source_sha256"]:
        raise ContentError("Little Garden: source PDF digest changed")
    doc = book_draft(edition, source_bytes)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temporary:
        root = Path(temporary)
        assets = root / "assets"
        assets.mkdir()
        with pymupdf.open(stream=source_bytes, filetype="pdf") as pdf:
            if len(pdf) != edition["source_pdf_pages"]:
                raise ContentError("Little Garden: source PDF page count changed")
            render_cover(pdf, assets / "page_01.png")
            for number, page in enumerate(edition["pages"][1:], start=2):
                spread = pdf[page["pdf_page"] - 1]
                if spread.get_text().strip():
                    raise ContentError(f"Little Garden: expected wordless PDF page {page['pdf_page']}")
                render_spread(spread, assets / f"page_{number:02d}.png")
        staged, report = stage_pdf_book(edition, doc, root)
        write_guide(edition, staged)
        staged.rename(output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-pdf", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args()
    if args.zip and (args.zip.exists() or args.zip.resolve() == args.output_dir.resolve()):
        raise ContentError("Little Garden: use a new ZIP destination")
    report = build_preview(args.source_pdf, args.output_dir)
    if args.zip:
        write_review_zip(args.output_dir, args.zip)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
