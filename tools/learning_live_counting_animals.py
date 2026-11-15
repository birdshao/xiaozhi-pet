"""Stage Storybooks Canada’s Chinese Counting Animals with the original narration."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from urllib.request import HTTPRedirectHandler, Request, build_opener

from content_pipeline.adapters.global_asp import import_global_asp
from content_pipeline.packaging import stage_book
from content_pipeline.review_packet import make_review_packet
from content_pipeline.review_templates import make_review_template
from content_pipeline.schema import ContentError, write_json
from content_pipeline.speech import _ffmpeg_binary


SOURCE = Path(__file__).resolve().parents[1] / "curriculum/pilots/counting_animals.media.json"
MAX_DOWNLOAD = 2_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ContentError("Counting Animals: upstream redirect rejected")


def fetch_pinned(media: dict) -> bytes:
    request = Request(media["url"], headers={"User-Agent": "xiaozhi-pet-content-preview/1.0"})
    with build_opener(NoRedirect).open(request, timeout=25) as response:
        data = response.read(MAX_DOWNLOAD + 1)
    if (not data or len(data) > MAX_DOWNLOAD
            or hashlib.sha256(data).hexdigest() != media["sha256"]):
        raise ContentError(f"Counting Animals: source digest changed: {media['url']}")
    return data


def build_preview(output: Path) -> dict:
    if output.exists():
        raise ContentError("Counting Animals: use a new output directory")
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    ffmpeg = _ffmpeg_binary()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        root = Path(temp) / "preview"
        assets = root / "assets"
        assets.mkdir(parents=True)
        markdown = fetch_pinned(source["text"])
        doc = import_global_asp(
            markdown.decode("utf-8"), source_item_id=source["text_path"],
            source_url=source["work_url"], source_ref=source["text_ref"],
            content_id=source["content_id"], license_id=source["license_id"],
            skills=["math.count_1_5"],
        )
        if len(doc["pages"]) != len(source["pages"]):
            raise ContentError("Counting Animals: source page alignment changed")
        for number, media in enumerate(source["pages"], start=2):
            for kind, extension in (("image", "jpg"), ("audio", "mp3")):
                suffix = f"/{number:02d}.{extension}"
                if not all(media[kind][key].endswith(suffix) for key in ("path", "url")):
                    raise ContentError(f"Counting Animals: {kind} out of sequence on page {number - 1}")
        doc["source"]["creators"]["narration"] = [source["reader"]]
        mapping = {}
        for page, media in zip(doc["pages"], source["pages"]):
            n = page["number"]
            stem = f"page_{n:02d}"
            jpg = assets / f"{stem}.jpg"
            mp3 = assets / f"{stem}.mp3"
            wav = assets / f"{stem}.wav"
            jpg.write_bytes(fetch_pinned(media["image"]))
            mp3.write_bytes(fetch_pinned(media["audio"]))
            subprocess.run(
                [ffmpeg, "-nostdin", "-v", "error", "-f", "mp3", "-i", str(mp3),
                 "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(wav)],
                check=True, timeout=30,
            )
            page["image_ref"] = media["image"]["path"]
            for kind in ("image", "audio"):
                doc["source"]["source_files"].append({
                    "path": media[kind]["path"], "sha256": media[kind]["sha256"],
                })
            mapping[str(n)] = {"image": jpg.name, "audio": wav.name}

        lcir = root / "counting_animals.lcir.json"
        map_file = assets / "assets.json"
        write_json(lcir, doc)
        write_json(map_file, {"schema_version": 1, "pages": mapping})
        staged = root / "staged"
        candidate = stage_book(lcir, map_file, staged)
        make_review_packet(staged)
        make_review_template(staged, kind="book")
        write_json(staged / "upstream-media.json", source)
        report = {
            "status": "draft", "content_id": doc["content_id"],
            "story_pages": len(doc["pages"]), "reader": source["reader"],
            "preview_frames": len(candidate["preview_files"]),
            "checked_hash": candidate["checked_hash"],
        }
        write_json(root / "preview-report.json", report)
        root.rename(output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build_preview(args.output_dir), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
