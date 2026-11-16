"""Shared staging for narrated Book Dash picture books."""

from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from content_pipeline.packaging import stage_book
from content_pipeline.review_packet import make_review_packet
from content_pipeline.review_templates import make_review_template
from content_pipeline.schema import ContentError, write_json
from content_pipeline.speech import narrate_book


def enhance_epaper_illustration(artwork):
    """Preserve coloured edges that otherwise disappear at four grey levels."""
    from PIL import Image, ImageChops, ImageFilter, ImageOps

    edges = Image.new("L", artwork.size)
    for channel in artwork.filter(ImageFilter.GaussianBlur(0.4)).split():
        detail = ImageChops.difference(channel, channel.filter(ImageFilter.GaussianBlur(1.6)))
        edges = ImageChops.lighter(edges, detail)
    visible_edges = edges.point(lambda value: min(100, max(0, (value - 3) * 4)))
    grey = ImageOps.autocontrast(ImageOps.grayscale(artwork), cutoff=0.6)
    return ImageChops.subtract(grey, visible_edges)


def stage_bookdash_preview(edition: dict, doc: dict, work: Path) -> tuple[Path, dict]:
    assets = work / "assets"
    lcir = work / "draft.json"
    write_json(lcir, doc)
    audio = narrate_book(lcir, assets, voice=edition["voice"],
                         provider=edition.get("voice_provider", "edge-tts"))
    mapping = {
        str(page["number"]): {
            "image": f"page_{page['number']:02d}.png",
            "audio": f"audio/page_{page['number']:02d}.wav",
        }
        for page in doc["pages"]
    }
    map_path = assets / "assets.json"
    write_json(map_path, {"schema_version": 1, "pages": mapping})
    staged = work / "staged"
    candidate = stage_book(lcir, map_path, staged)
    make_review_packet(staged)
    make_review_template(staged, kind="book")
    write_json(staged / "edition.json", edition)
    write_json(staged / "audio.manifest.json", audio)
    report = {
        "status": "review_pending",
        "content_id": edition["content_id"],
        "checked_hash": candidate["checked_hash"],
        "story_spreads": len(doc["pages"]) - 1,
        "narration_clips": len(audio["audio"]),
        "preview_frames": len(candidate["preview_files"]),
    }
    write_json(staged / "preview-report.json", report)
    return staged, report


def write_review_zip(folder: Path, destination: Path) -> None:
    if destination.exists():
        raise ContentError("Review archive: use a new ZIP destination")
    files = sorted(file for file in folder.rglob("*") if file.is_file())
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temporary:
        candidate = Path(temporary) / destination.name
        with ZipFile(candidate, "x", compression=ZIP_DEFLATED) as archive:
            for file in files:
                archive.write(file, file.relative_to(folder).as_posix())
        candidate.rename(destination)
