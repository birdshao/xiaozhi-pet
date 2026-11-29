"""Build the three reviewed Tuantuan courses as one offline release directory."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from content_pipeline.game_packaging import MAX_GAME_WAV, _manifest, build_reviewed_game
from content_pipeline.packaging import _asset, _hash
from content_pipeline.schema import ContentError, canonical_json, write_json
from tools import game_pack
from tools.tuantuan_usb_update import PILOT_COURSES, UpdateError, prepare_pilot_batch

V10_RELEASE_COURSES = {
    "shapes_stars": (20031, "shapes_stars"),
    "size_compare": (20032, "size_compare"),
    "count_plus": (20033, "count_plus"),
    "animal_habits": (20034, "animal_habits"),
    "block_tower": (20035, "block_tower"),
    "good_habits": (20036, "good_habits"),
}
ALL_RELEASE_COURSES = {**PILOT_COURSES, **V10_RELEASE_COURSES}


def _copy_stage(source: Path, dest: Path) -> None:
    candidate = _manifest(source)
    candidate["checked_hash"] = _hash(canonical_json(candidate))
    if candidate != json.loads((source / "candidate.json").read_text(encoding="utf-8")):
        raise ContentError("staged game content changed since candidate generation")
    dest.mkdir()
    for name in ("lesson.json", "game.json", "attribution.json", "candidate.json"):
        shutil.copyfile(source / name, dest / name)
    for name in candidate["audio_files"]:
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_asset(source, name, max_size=MAX_GAME_WAV), target)


def _verify_v10_package(path: Path, content_id: int, game_id: str) -> None:
    payload = path.read_bytes()
    parsed = game_pack.parse(payload)
    manifest = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    if parsed["content_id"] != content_id or manifest.get("game_id") != game_id:
        raise UpdateError(f"{path}: content_id or game_id mismatch")
    if manifest.get("placeholder") is not False or manifest.get("reviewed") is not True:
        raise UpdateError(f"{path}: release requires reviewed non-placeholder KPG1")


def build_release(stage: Path, reviews: Path, output: Path,
                  *, include_v10: bool = False) -> dict:
    """Publish reviewed course packages together after the reviewed-content checks pass."""
    if output.exists() or output.is_symlink():
        raise ContentError("course release needs a new output directory")
    targets = ALL_RELEASE_COURSES if include_v10 else PILOT_COURSES
    missing = [f"{name}.json" for name in targets if not (reviews / f"{name}.json").is_file()]
    if missing:
        raise ContentError(f"missing adult review files: {', '.join(missing)}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        release = work / "release"
        results = []
        pilot_packages = []
        for name, (content_id, game_id) in targets.items():
            snapshot = work / name
            package = release / f"{name}.kpg"
            try:
                _copy_stage(stage / name, snapshot)
                result = build_reviewed_game(snapshot, reviews / f"{name}.json", package)
            except (OSError, ValueError) as exc:
                raise ContentError(f"{name}: {exc}") from exc
            results.append({
                "file": package.name, "manifest": package.with_suffix(".manifest.json").name,
                "content_id": content_id, **result,
            })
            if name in PILOT_COURSES:
                pilot_packages.append(package)
            else:
                _verify_v10_package(package, content_id, game_id)
        prepare_pilot_batch(pilot_packages)
        report = {"schema": "TUANTUAN_COURSE_RELEASE1", "courses": results}
        write_json(release / "course-release.json", report)
        if output.exists() or output.is_symlink():
            raise ContentError("course release needs a new output directory")
        release.rename(output)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage-dir", required=True, type=Path, help="course review bundle")
    parser.add_argument("--review-dir", required=True, type=Path,
                        help="directory of completed <course>.json review files")
    parser.add_argument("--output-dir", required=True, type=Path, help="new local release directory")
    parser.add_argument("--include-v10", action="store_true",
                        help="also build and verify the six V10 enlightenment courses")
    args = parser.parse_args(argv)
    try:
        result = build_release(args.stage_dir, args.review_dir, args.output_dir,
                               include_v10=args.include_v10)
    except (OSError, UpdateError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
