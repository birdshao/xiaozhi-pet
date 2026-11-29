#!/usr/bin/env python3
"""V9-3C (G3): draft KPS1 sound-guess packs + adult review checklist for CI.

Generates deterministic synthetic KPS1 test packs (`guess_animals.kps`,
`guess_vehicles.kps`, `guess_music.kps`, `guess_daily.kps`) and an adult review
& licensing checklist (`REVIEW_CHECKLIST.md`) so the host/CI C++ suite can
exercise `SoundPackReader` + `SoundGuessSession` end-to-end without shipping
unreviewed audio as child content.

Safety & review gate:
  - Every generated `.manifest.json` explicitly sets `approved: false`,
    `reviewed: false`, `draft: true`, `placeholder: true`, and
    `status: "draft_needs_adult_audition"`.
  - Production TF cards require real recordings or licensed clips audited by an
    adult via `python -m tools.sound_extras build ... --reviewed`; when no pack
    is present on the card, `SoundAnimals` / `SoundVehicles` / `SoundHome`
    refuse cleanly (`reason=no_content`) rather than playing fake beeps, while
    `SoundMusic` uses its offline procedural instrument synthesiser.

Usage:
  python -m tools.make_sound_guess_draft --output build/sound-guess-draft
  python -m tools.make_sound_guess_draft --checklist
"""
from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import re
import sys
import zlib
from pathlib import Path

from tools import sound_extras as se
from tools import sound_pack as sp

ROOT = Path(__file__).resolve().parent.parent
SOUND_GUESS_CC = ROOT / "firmware/components/kid_app/src/sound_guess.cc"
GUESS_PACKS = ("guess_animals", "guess_vehicles", "guess_music", "guess_daily")

_ITEM_BLOCK_RE = re.compile(
    r"constexpr SoundGuessItem (k\w+Items)\[\] = \{(.*?)\};", re.S
)
_ITEM_ROW_RE = re.compile(r'\{(\d+),\s*[^,]+,\s*"(\w+)"\}')

_BLOCK_TO_PACK = {
    "kAnimalItems": "guess_animals",
    "kVehicleItems": "guess_vehicles",
    "kMusicItems": "guess_music",
    "kHomeItems": "guess_daily",
}


def firmware_items(source: Path = SOUND_GUESS_CC) -> dict[str, list[tuple[int, str]]]:
    """Reads (clip_id, stem) per pack from firmware sound_guess.cc."""
    text = source.read_text(encoding="utf-8")
    out: dict[str, list[tuple[int, str]]] = {}
    for block_name, body in _ITEM_BLOCK_RE.findall(text):
        pack = _BLOCK_TO_PACK.get(block_name)
        if pack is None:
            continue
        out[pack] = [(int(cid), stem) for cid, stem in _ITEM_ROW_RE.findall(body)]
    return out


def verify_firmware_sync(source: Path = SOUND_GUESS_CC) -> dict[str, list[tuple[int, str]]]:
    """Ensures firmware SoundGuessItems and tools/sound_extras.py stay in lockstep."""
    fw = firmware_items(source)
    if set(fw) != set(GUESS_PACKS):
        raise ValueError(f"pack set mismatch: firmware={sorted(fw)} expected={list(GUESS_PACKS)}")
    for pack in GUESS_PACKS:
        want = [(item.id, item.name) for item in se.items(pack)]
        if fw[pack] != want:
            raise ValueError(f"{pack}: firmware items {fw[pack]} != sound_extras {want}")
    return fw


def _draft_pcm(pack_index: int, item_id: int, seconds: float = 0.45) -> bytes:
    """Deterministic distinct test signal per (pack, clip_id) for KPS1 CI tests."""
    frames = int(sp.RATE * seconds)
    f0 = 260 + pack_index * 95 + item_id * 37
    f1 = f0 + 110 + (item_id % 3) * 45
    pcm = array.array("h")
    half = frames // 2
    for n in range(frames):
        freq = f0 if n < half else f1
        local = n if n < half else (n - half)
        seg = half if n < half else (frames - half)
        env = min(1.0, local / (0.008 * sp.RATE), (seg - local) / (0.025 * sp.RATE))
        sample = int(3200 * max(0.0, env) * math.sin(2.0 * math.pi * freq * local / sp.RATE))
        pcm.append(sample)
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm.tobytes()


def review_checklist() -> str:
    """Markdown adult audition & licensing checklist for all 4 SoundGuess themes."""
    verify_firmware_sync()
    lines = [
        "# V9 声音猜猜看（G3）素材采集与成人试听审核表",
        "",
        "> **状态：草稿待采集 / 待成人试听（`approved: false`）**",
        "> - `guess_animals`、`guess_vehicles`、`guess_daily` 成品卡必须使用真实录音或明确授权素材；无包时固件自动按 `reason=no_content` 拒绝，绝不用假蜂鸣冒充。",
        "> - `guess_music` 支持无卡离线程序乐器合成回退；若放入真实乐器录音包则优先播放录音。",
        "",
    ]
    for pack in GUESS_PACKS:
        zh = se.CATEGORY_ZH[pack]
        rows = se.items(pack)
        fallback = "内置程序乐器合成（无卡可玩）" if pack == "guess_music" else "无包拒绝（`no_content`）"
        lines += [
            f"## `{pack}.kps` — {zh}（{len(rows)} 题，无卡策略：{fallback}）",
            "",
            "| 勾选 | clip_id | 文件名 | 中文名 | 最长时长 | 录音来源 / 授权说明 | 成人试听签字 |",
            "|---|---:|---|---|---|---|---|",
        ]
        for item in rows:
            lines.append(
                f"| [ ] | {item.id} | `{item.name}.wav` | {item.text} | {item.max_seconds} 秒 | TODO 真实录音/CC0 | 待审核 |"
            )
        lines.append("")
    return "\n".join(lines)


def build_drafts(
    out_dir: Path,
    *,
    packs: tuple[str, ...] = GUESS_PACKS,
    limit_clips: int | None = None,
    revision: int = 1,
) -> dict[str, dict]:
    """Writes draft KPS1 test packs + unapproved manifests + REVIEW_CHECKLIST.md."""
    verify_firmware_sync()
    sounds_dir = out_dir / "sounds"
    sounds_dir.mkdir(parents=True, exist_ok=True)
    manifests: dict[str, dict] = {}

    for p_idx, pack in enumerate(packs):
        rows = se.items(pack)
        if limit_clips is not None:
            rows = rows[:limit_clips]
        if not rows:
            raise ValueError(f"{pack}: limit_clips produced 0 clips")
        pcm_map: dict[int, bytes] = {}
        clip_entries = []
        for item in rows:
            pcm = _draft_pcm(p_idx, item.id)
            pcm_map[item.id] = pcm
            clip_entries.append({
                "id": item.id,
                "name": item.name,
                "kind": item.kind,
                "text": item.text,
                "duration_ms": len(pcm) * 1000 // (2 * sp.RATE),
                "crc32": f"{zlib.crc32(pcm):08x}",
                "approved": False,
            })
        blob = sp.encode(pcm_map, revision=revision)
        sp.decode(blob)
        kps_path = sounds_dir / f"{pack}.kps"
        sp._write_atomic(kps_path, blob)

        all_known = se.items(pack)
        manifest = {
            "format": "KPS1",
            "version": sp.VERSION,
            "package_type": "soundpack",
            "pack_id": pack,
            "category": se.CATEGORY_ZH[pack],
            "revision": revision,
            "bytes": len(blob),
            "sha256": hashlib.sha256(blob).hexdigest(),
            "approved": False,
            "reviewed": False,
            "draft": True,
            "placeholder": True,
            "status": "draft_needs_adult_audition",
            "sd_path": f"/sounds/{pack}.kps",
            "clips": clip_entries,
            "missing": sorted(i.name for i in all_known if i.id not in pcm_map),
        }
        manifest_path = kps_path.with_suffix(".manifest.json")
        sp._write_atomic(
            manifest_path,
            (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )
        manifests[pack] = manifest

    checklist_text = review_checklist()
    sp._write_atomic(out_dir / "REVIEW_CHECKLIST.md", checklist_text.encode("utf-8"))
    sp._write_atomic(
        out_dir / "README-DRAFT-ONLY.txt",
        (
            "DRAFT TEST PACKS FOR CI / HOST VERIFICATION ONLY (approved=false).\n"
            "Do NOT copy synthetic draft packs to a child's TF card as finished content.\n"
            "Record real licensed sounds and run `python -m tools.sound_extras build --reviewed`.\n"
        ).encode("utf-8"),
    )
    return manifests


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--output", type=Path, help="Directory to write draft KPS1 packs")
    parser.add_argument("--checklist", action="store_true", help="Print adult review checklist")
    parser.add_argument("--packs", nargs="*", choices=GUESS_PACKS, default=list(GUESS_PACKS))
    parser.add_argument("--limit-clips", type=int, default=None)
    parser.add_argument("--approve", action="store_true", help="Rejected for synthetic drafts")
    args = parser.parse_args(argv)

    try:
        if args.approve:
            raise ValueError("synthetic draft packs cannot be marked --approve; use real recordings")
        if args.checklist:
            print(review_checklist())
        if args.output is not None:
            manifests = build_drafts(
                args.output, packs=tuple(args.packs), limit_clips=args.limit_clips
            )
            total_clips = sum(len(m["clips"]) for m in manifests.values())
            print(
                f"wrote {len(manifests)} draft packs ({total_clips} clips, approved=false) to {args.output}"
            )
        if not args.checklist and args.output is None:
            parser.error("pass --output <dir> and/or --checklist")
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
