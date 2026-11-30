"""Prepare one review folder or compile the reviewed Rainy Post Office theme."""
from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from content_pipeline.game_packaging import _manifest as game_manifest, build_reviewed_game
from content_pipeline.game_review import make_game_review_packet
from content_pipeline.packaging import MAX_IMAGE_INPUT, MAX_WAV_INPUT, _asset, _hash, _sha_file, _write_epaper_previews
from content_pipeline.review_templates import BOOK_CHECKS, make_review_template
from content_pipeline.schema import ContentError, canonical_json, write_json
from tools.story_pack import make_pack

BOOK = "rainy_post_office"
GAME = "post_office_cards"
BOOK_ATTESTATIONS = (*BOOK_CHECKS, "voice_terms_cleared")

TUANTUAN_MASCOT_SVG = (
    '<svg viewBox="0 0 120 120" width="72" height="72" role="img" aria-label="团团标准形象" '
    'style="vertical-align:middle;margin-right:.6rem;flex:none" xmlns="http://www.w3.org/2000/svg">'
    '<ellipse cx="60" cy="110" rx="34" ry="6" fill="#aaa"/>'
    '<path d="M84 96 Q104 90 102 72 Q96 70 90 84" fill="#fff" stroke="#111" stroke-width="4" stroke-linecap="round"/>'
    '<line x1="95" y1="79" x2="101" y2="82" stroke="#111" stroke-width="3"/>'
    '<path d="M36 74 L84 74 L92 106 L28 106 Z" fill="#fff" stroke="#111" stroke-width="4" stroke-linejoin="round"/>'
    '<ellipse cx="60" cy="92" rx="18" ry="12" fill="#bbb"/>'
    '<rect x="38" y="72" width="44" height="7" rx="3" fill="#555" stroke="#111" stroke-width="3"/>'
    '<circle cx="60" cy="80" r="6" fill="#fff" stroke="#111" stroke-width="2.5"/>'
    '<circle cx="60" cy="81" r="1.8" fill="#111"/>'
    '<polygon points="24,42 28,10 49,26" fill="#fff" stroke="#111" stroke-width="4" stroke-linejoin="round"/>'
    '<polygon points="29,38 31,18 44,28" fill="#aaa" stroke="#111" stroke-width="2"/>'
    '<polygon points="96,42 92,10 71,26" fill="#fff" stroke="#111" stroke-width="4" stroke-linejoin="round"/>'
    '<polygon points="91,38 89,18 76,28" fill="#aaa" stroke="#111" stroke-width="2"/>'
    '<ellipse cx="60" cy="50" rx="38" ry="31" fill="#fff" stroke="#111" stroke-width="4"/>'
    '<line x1="51" y1="22" x2="53" y2="33" stroke="#111" stroke-width="3.5" stroke-linecap="round"/>'
    '<line x1="60" y1="20" x2="60" y2="34" stroke="#111" stroke-width="3.8" stroke-linecap="round"/>'
    '<line x1="69" y1="22" x2="67" y2="33" stroke="#111" stroke-width="3.5" stroke-linecap="round"/>'
    '<ellipse cx="36" cy="59" rx="7.5" ry="4.2" fill="#aaa"/>'
    '<ellipse cx="84" cy="59" rx="7.5" ry="4.2" fill="#aaa"/>'
    '<ellipse cx="45" cy="49" rx="6.5" ry="7.8" fill="#111"/>'
    '<circle cx="43" cy="46.5" r="2.4" fill="#fff"/>'
    '<circle cx="47.2" cy="51.8" r="1.2" fill="#fff"/>'
    '<ellipse cx="75" cy="49" rx="6.5" ry="7.8" fill="#111"/>'
    '<circle cx="73" cy="46.5" r="2.4" fill="#fff"/>'
    '<circle cx="77.2" cy="51.8" r="1.2" fill="#fff"/>'
    '<polygon points="56,56 64,56 60,61" fill="#555" stroke="#111" stroke-width="2"/>'
    '<path d="M52 62 Q56 67 60 62 Q64 67 68 62" fill="none" stroke="#111" stroke-width="2.8" stroke-linecap="round"/>'
    '<line x1="28" y1="54" x2="12" y2="51" stroke="#111" stroke-width="2.2" stroke-linecap="round"/>'
    '<line x1="28" y1="60" x2="12" y2="63" stroke="#111" stroke-width="2.2" stroke-linecap="round"/>'
    '<line x1="92" y1="54" x2="108" y2="51" stroke="#111" stroke-width="2.2" stroke-linecap="round"/>'
    '<line x1="92" y1="60" x2="108" y2="63" stroke="#111" stroke-width="2.2" stroke-linecap="round"/>'
    '</svg>'
)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _book_candidate(stage: Path, *, book_id: str = BOOK, content_id: int = 1011,
                    extra_files: tuple[str, ...] = ()) -> tuple[dict, dict]:
    book = _read(stage / "book.json")
    status = _read(stage / "DRAFT_STATUS.json")
    if (book.get("book_id"), book.get("content_id")) != (book_id, content_id) or book.get("approved") is not False:
        raise ContentError(f"expected the unapproved {book_id} book")
    if status.get("status") != "draft" or status.get("approved_flags_set") is not False:
        raise ContentError("book source must retain its unapproved draft status")
    paths = {"book.json": MAX_IMAGE_INPUT, "DRAFT_STATUS.json": MAX_IMAGE_INPUT}
    paths.update(dict.fromkeys(extra_files, MAX_IMAGE_INPUT))
    for page in book["pages"]:
        if page.get("approved") is not False:
            raise ContentError("book page already marked approved")
        paths[page["image"]] = MAX_IMAGE_INPUT
        paths[page["audio"]] = MAX_WAV_INPUT
        if page.get("reveal_image") is not None:
            paths[page["reveal_image"]] = MAX_IMAGE_INPUT
        if page.get("reveal_audio") is not None:
            paths[page["reveal_audio"]] = MAX_WAV_INPUT
        for question in page.get("questions", []):
            if question.get("approved") is not False:
                raise ContentError("book question already marked approved")
            paths[question["prompt_audio"]] = MAX_WAV_INPUT
            for option in question["options"]:
                paths[option["icon"]] = MAX_IMAGE_INPUT
                paths[option["audio"]] = MAX_WAV_INPUT
    candidate = {"kind": f"{book_id}_book", "voice_source": status["audio"],
                 "files": {name: _sha_file(_asset(stage, name, max_size=limit), limit)
                           for name, limit in sorted(paths.items())}}
    candidate["checked_hash"] = _hash(canonical_json(candidate))
    return book, candidate


def _copy_files(source: Path, target: Path, files) -> None:
    for name in files:
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, dest)


def _game_candidate(stage: Path) -> dict:
    source = _read(stage / "game.json")
    if (source.get("game_id"), source.get("content_id")) != (GAME, 20021):
        raise ContentError("expected the Post Office Cards game")
    candidate = game_manifest(stage)
    candidate["checked_hash"] = _hash(canonical_json(candidate))
    if candidate != _read(stage / "candidate.json"):
        raise ContentError("game assets changed since staging")
    return candidate


def _copy_game(source: Path, target: Path, candidate: dict) -> None:
    _copy_files(source, target, ("lesson.json", "game.json", "attribution.json", "candidate.json",
                                 *candidate["audio_files"]))
    if _game_candidate(target) != candidate:
        raise ContentError("game assets changed while copying")


def _book_page(stage: Path, book: dict, *, show_icons: bool = False) -> None:
    def audio(name: str, label: str) -> str:
        return f'<p>{escape(label)}</p><audio controls preload="none" src="{escape(name, quote=True)}"></audio>'

    sections = []
    for page in book["pages"]:
        number = page["number"]
        _write_epaper_previews(stage, page["image"], number)
        figures = "".join(f'<figure><img alt="{label}" src="preview/page_{number:02d}_{mode}.png"><figcaption>{label}</figcaption></figure>'
                          for mode, label in (("mono", "黑白"), ("grey", "四灰")))
        if page.get("reveal_image"):
            figures += f'<figure><img alt="机关揭晓后" src="{escape(page["reveal_image"], quote=True)}"><figcaption>机关揭晓后（{escape(str(page.get("action", "")))}）</figcaption></figure>'
        content = audio(page["audio"], page["text"])
        if page.get("reveal_audio"):
            content += audio(page["reveal_audio"], "机关揭晓音效")
        for question in page.get("questions", []):
            content += audio(question["prompt_audio"], question["prompt"])
            for option in question["options"]:
                jump = option["goto"]
                if show_icons:
                    content += f'<img style="width:96px" src="{escape(option["icon"], quote=True)}" alt="{escape(option["label"], quote=True)}">'
                    content += f'<a href="#p{jump}">{escape(option["label"])} · 第 {jump} 页</a>'
                else:
                    content += f'<a href="#p{jump}">查看第 {jump} 页</a>'
                content += audio(option["audio"], option["label"])
        if show_icons and not page.get("questions"):
            following = page.get("next", number + 1)
            if type(following) is int and following <= len(book["pages"]):
                content += f'<p><a href="#p{following}">继续到第 {following} 页</a></p>'
            elif following == "end":
                content += '<p><a href="../index.html#activity-title">一起玩亲子翻牌</a></p>'
        sections.append(f'<section id="p{number}"><h2>第 {number} 页</h2><div>{figures}</div>{content}</section>')
    _html(stage / "index.html", book["title"],
          '<p><a href="../index.html">回到主题审阅</a> · <a href="review.template.json">绘本审核模板</a></p>'
          + "".join(sections))


def _reviewed_book_manifest(stage: Path, review_file: Path, book: dict, candidate: dict) -> dict:
    review = _read(review_file)
    name = review.get("reviewer", "")
    if (candidate != _read(stage / "candidate.json") or review.get("status") != "reviewed"
            or review.get("checked_hash") != candidate["checked_hash"]
            or not isinstance(name, str) or not 1 <= len(name.strip()) <= 40
            or review.get("attestations") != dict.fromkeys(BOOK_ATTESTATIONS, True)):
        raise ContentError("book requires a complete adult review of the current candidate")
    if candidate["voice_source"] == "tone_placeholder":
        raise ContentError("book test tones cannot be packaged as reviewed")
    book.update(approved=True, reviewer=name.strip(), checked_hash=candidate["checked_hash"])
    for page in book["pages"]:
        page["approved"] = True
        for question in page.get("questions", []):
            question["approved"] = True
    return book


def _html(path: Path, title: str, content: str) -> None:
    safe_title = escape(title)
    path.write_text(
        f'<!doctype html><html lang="zh-Hans"><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{safe_title}</title>'
        '<style>body{margin:2rem auto;padding:0 1rem;max-width:52rem;color:#26231f;font:17px/1.6 system-ui;background:#faf7ef}header.brand{display:flex;align-items:center;margin-bottom:.75rem}section{padding:1rem 0;border-top:1px solid #cec5b7}section div{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,18rem),1fr));gap:1rem}figure{margin:0}img{width:100%;display:block}a{color:#205c51}audio{max-width:100%}</style>'
        f'<header class="brand">{TUANTUAN_MASCOT_SVG}<h1>{safe_title}</h1></header>{content}</html>', encoding="utf-8")


def prepare(book_dir: Path, game_dir: Path, output: Path) -> None:
    """Copy the draft assets and render fresh HTML with unsigned review templates."""
    if output.exists():
        raise ContentError("use a new theme review directory")
    _, source_book = _book_candidate(book_dir)
    verified_game = _game_candidate(game_dir)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as work:
        root = Path(work) / "theme"
        books, games = root / "book", root / "game"
        _copy_files(book_dir, books, source_book["files"])
        book, candidate = _book_candidate(books)
        if candidate != source_book:
            raise ContentError("book assets changed during preparation")
        write_json(books / "candidate.json", candidate)
        write_json(books / "review.template.json", {"status": "review_pending", "reviewer": "",
                   "checked_hash": candidate["checked_hash"], "attestations": dict.fromkeys(BOOK_ATTESTATIONS, False)})
        _book_page(books, book)
        _copy_game(game_dir, games, verified_game)
        make_game_review_packet(games)
        make_review_template(games, kind="game")
        _html(root / "index.html", "雨天邮局 · 成人审阅", """
<section><h2>绘本</h2><p>用黑白和四灰预览检查图卡和角色。第 2 页分别选小鸟和小狗，确认两条路都在第 7 页合流。</p><a href="book/index.html">逐页看图和试听</a> · <a href="book/review.template.json">绘本审核模板</a></section>
<section><h2>小游戏</h2><p>试听 12 道题。重点核对大小题的声音没有泄露答案、点数与图卡一致。</p><a href="game/review/index.html">逐题试听和验题</a> · <a href="game/review.template.json">游戏审核模板</a></section>
<p>成人审核后填写独立的审核文件。素材一旦改动，重新生成审阅包后再审核。</p>""")
        root.rename(output)


def build(stage: Path, book_review: Path, game_review: Path, output: Path) -> dict:
    """Publish both device files together after their separate reviews pass."""
    if output.exists():
        raise ContentError("use a new theme output directory")
    book_stage, game_stage = stage / "book", stage / "game"
    book, candidate = _book_candidate(book_stage)
    book = _reviewed_book_manifest(book_stage, book_review, book, candidate)
    game_candidate = _game_candidate(game_stage)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as work:
        root = Path(work)
        source, compiled = root / "source", root / "release"
        _copy_files(book_stage, source, candidate["files"])
        if _book_candidate(source)[1] != candidate:
            raise ContentError("book assets changed while copying")
        write_json(source / "book.json", book)
        game_source = root / "game"
        _copy_game(game_stage, game_source, game_candidate)
        book_target = compiled / "books" / f"{BOOK}.kpb"
        game_target = compiled / "games" / "post_office.kpg"
        book_pack = make_pack(source / "book.json", book_target, reviewed=True)
        game_pack = build_reviewed_game(game_source, game_review, game_target)
        report = {"book": {"path": f"books/{BOOK}.kpb", "sha256": book_pack["sha256"],
                           "checked_hash": candidate["checked_hash"]},
                  "game": {"path": "games/post_office.kpg", "sha256": game_pack["sha256"],
                           "checked_hash": game_pack["checked_hash"]}}
        write_json(compiled / "theme-manifest.json", report)
        compiled.rename(output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    staging = commands.add_parser("prepare")
    staging.add_argument("--book-dir", type=Path, required=True)
    staging.add_argument("--game-dir", type=Path, required=True)
    packing = commands.add_parser("build")
    packing.add_argument("--stage-dir", type=Path, required=True)
    packing.add_argument("--book-review", type=Path, required=True)
    packing.add_argument("--game-review", type=Path, required=True)
    for command in (staging, packing):
        command.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.book_dir, args.game_dir, args.output_dir)
    else:
        print(json.dumps(build(args.stage_dir, args.book_review, args.game_review, args.output_dir), ensure_ascii=False))


if __name__ == "__main__":
    main()
