#!/usr/bin/env python3
"""Export KEP1 flashcard packs (English V18 540w + Hanzi + Poetry) for the preview portal.

Decodes the exact 1-bit 240x192 e-Paper hero bitmaps and 24 kHz IMA ADPCM audio clips
directly from the real `.kep` binary packs so the web preview is pixel-identical to
the 3.97" e-Paper screen.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import re
import sys
import wave
from typing import Any

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.build_hanzi_poetry_packs import HANZI_CARDS, POETRY_CARDS
from tools.english_500_catalogue import CATEGORIES
from tools.english_pack import (
    CODEC_IMA_ADPCM,
    HERO_BYTES,
    HERO_H,
    HERO_W,
    SAMPLE_RATE,
    decode_ima_adpcm,
    parse_kep_pack,
)

DEFAULT_PREVIEW_ROOT = Path(r"C:\Users\bird\dev\xiaozhi-pet-preview")
DEFAULT_ENGLISH_DIR = ROOT / "build" / "english_packs"
DEFAULT_EXTRA_DIR = ROOT / "build" / "tf_full_bundle" / "english"

# Paper and ink grayscale values matching the e-Paper preview palette.
PAPER_LUMA = 247
INK_LUMA = 18


def _safe_slug(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return cleaned or "card"


def _hero_bits_to_png(hero_bits: bytes, out_path: Path) -> None:
    """Decode 240x192 MSB-first 1-bit bitmap (bit 1 = ink) into a crisp grayscale PNG."""
    if len(hero_bits) != HERO_BYTES:
        raise ValueError(f"Expected {HERO_BYTES} hero bytes, got {len(hero_bits)}")
    packed = np.frombuffer(hero_bits, dtype=np.uint8)
    bits = np.unpackbits(packed, bitorder="big").reshape((HERO_H, HERO_W))
    pixels = np.where(bits == 1, INK_LUMA, PAPER_LUMA).astype(np.uint8)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(pixels, mode="L").save(out_path, format="PNG", optimize=True)


def _decode_slice_to_wav(data: bytes, codec: int, sl: dict[str, Any], out_path: Path) -> bool:
    """Decode a KEP1 audio slice to a 24 kHz mono PCM16 WAV file."""
    nbytes = int(sl.get("bytes", 0))
    samples = int(sl.get("samples", 0))
    off = int(sl.get("offset", 0))
    if nbytes <= 0 or samples <= 0:
        return False
    raw = data[off : off + nbytes]
    if codec == CODEC_IMA_ADPCM:
        pcm16 = decode_ima_adpcm(raw, samples)
    else:
        pcm16 = raw
    if not pcm16:
        return False
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm16)
    return True


def _classify_art(pack_slug: str, art_spec: str) -> tuple[str, str, bool]:
    """Return (art_group, art_label_zh, is_v18_new)."""
    if pack_slug == "hanzi_nature":
        return "hanzi", "象形识字", False
    if pack_slug == "poetry_classics":
        return "poetry", "古诗童谣", False
    if art_spec.startswith("img:animals/"):
        return "v18_animal", "写实百科动物", True
    if art_spec.startswith(("img:v20/", "img:game/", "img:upgrades/")):
        return "v18_upgrade", "写实百科插画", True
    if art_spec.startswith("color:") and ":img:" in art_spec:
        return "v18_upgrade", "写实百科颜色卡", True
    if art_spec.startswith(("num:", "color:", "shape:", "math:")):
        return "composite", "图形/数字卡", False
    return "openmoji", "OpenMoji 图标", False


def _build_catalogue_index() -> tuple[dict[str, dict[str, Any]], dict[tuple[str, str], dict[str, str]]]:
    pack_meta: dict[str, dict[str, Any]] = {}
    word_meta: dict[tuple[str, str], dict[str, str]] = {}

    for cat in CATEGORIES:
        pack_meta[cat.slug] = {
            "pack_id": cat.pack_id,
            "title_en": cat.title_en,
            "title_zh": cat.title_zh,
            "kind": "english",
        }
        for w in cat.words:
            word_meta[(cat.slug, w.word_en.lower())] = {
                "word_zh": w.word_zh,
                "art_spec": w.art,
                "sub_en": w.sub_en,
            }

    pack_meta["hanzi_nature"] = {
        "pack_id": "16_hanzi_nature",
        "title_en": "Hanzi Pictograms",
        "title_zh": "象形识字",
        "kind": "hanzi",
    }
    for h in HANZI_CARDS:
        word_meta[("hanzi_nature", h.word_en.lower())] = {
            "word_zh": h.word_zh,
            "art_spec": f"hanzi:{h.vector_kind}",
            "sub_en": h.sub_en,
            "char": h.char,
        }

    pack_meta["poetry_classics"] = {
        "pack_id": "17_poetry_classics",
        "title_en": "Tang Poetry",
        "title_zh": "古诗童谣",
        "kind": "poetry",
    }
    for p in POETRY_CARDS:
        word_meta[("poetry_classics", p.word_en.lower())] = {
            "word_zh": p.word_zh,
            "art_spec": f"poetry:{p.motif}",
            "sub_en": f"{p.poet_zh} / {p.title_zh}",
            "poem_lines": " / ".join(p.lines),
        }

    return pack_meta, word_meta


def _export_single_pack(args: tuple[str, str, dict[str, Any], dict[str, dict[str, str]], bool]) -> dict[str, Any]:
    kep_path_str, flashcards_dir_str, p_meta, slug_words, export_audio = args
    kep_path = Path(kep_path_str)
    flashcards_dir = Path(flashcards_dir_str)

    data = kep_path.read_bytes()
    parsed = parse_kep_pack(data, verify_payloads=True)
    slug = parsed["slug"]
    pack_id = p_meta.get("pack_id") or kep_path.stem
    title_en = p_meta.get("title_en") or parsed["title_en"]
    title_zh = p_meta.get("title_zh") or title_en
    codec = parsed["audio_codec"]

    pack_out_dir = flashcards_dir / pack_id
    pack_out_dir.mkdir(parents=True, exist_ok=True)

    cards_out: list[dict[str, Any]] = []
    v18_count = 0

    for idx, w in enumerate(parsed["words"]):
        word_en = w["word_en"]
        w_extra = slug_words.get(word_en.lower(), {})
        word_zh = w_extra.get("word_zh", "")
        art_spec = w_extra.get("art_spec", "")
        sub_en = w_extra.get("sub_en") or w["sub_en"]
        art_group, art_label_zh, is_v18_new = _classify_art(slug, art_spec)
        if is_v18_new:
            v18_count += 1

        stem = f"{idx + 1:03d}_{_safe_slug(word_en)}"
        png_path = pack_out_dir / f"{stem}.png"
        art_off = w["art_offset"]
        hero_bits = data[art_off : art_off + HERO_BYTES]
        _hero_bits_to_png(hero_bits, png_path)

        audio_en_rel = ""
        audio_zh_rel = ""
        if export_audio:
            en_wav = pack_out_dir / f"{stem}_en.wav"
            if _decode_slice_to_wav(data, codec, w["en_clip"], en_wav):
                audio_en_rel = f"flashcards/{pack_id}/{stem}_en.wav"
            zh_wav = pack_out_dir / f"{stem}_zh.wav"
            if _decode_slice_to_wav(data, codec, w["zh_clip"], zh_wav):
                audio_zh_rel = f"flashcards/{pack_id}/{stem}_zh.wav"

        cards_out.append(
            {
                "id": f"{pack_id}_{idx + 1:03d}_{_safe_slug(word_en)}",
                "pack_id": pack_id,
                "pack_order": parsed["category_order"],
                "pack_slug": slug,
                "pack_title_en": title_en,
                "pack_title_zh": title_zh,
                "index": idx,
                "unit": (idx // 10) + 1,
                "slot": (idx % 10) + 1,
                "word_en": word_en,
                "word_zh": word_zh,
                "sub_en": sub_en,
                "art_spec": art_spec,
                "art_group": art_group,
                "art_label_zh": art_label_zh,
                "is_v18_new": is_v18_new,
                "image": f"flashcards/{pack_id}/{stem}.png",
                "audio_en": audio_en_rel,
                "audio_zh": audio_zh_rel,
            }
        )

    pack_summary = {
        "order": parsed["category_order"],
        "pack_id": pack_id,
        "slug": slug,
        "title_en": title_en,
        "title_zh": title_zh,
        "kind": p_meta.get("kind", "english"),
        "word_count": len(cards_out),
        "unit_count": (len(cards_out) + 9) // 10,
        "v18_count": v18_count,
        "source_kep": kep_path.name,
    }
    return {"pack": pack_summary, "cards": cards_out}


def discover_kep_files(english_dir: Path, extra_dir: Path | None = None) -> list[Path]:
    """Collect .kep files with english_dir taking precedence over extra_dir by filename."""
    by_name: dict[str, Path] = {}
    if extra_dir and extra_dir.is_dir():
        for p in sorted(extra_dir.glob("*.kep")):
            by_name[p.name] = p
    if english_dir and english_dir.is_dir():
        for p in sorted(english_dir.glob("*.kep")):
            by_name[p.name] = p
    return [by_name[name] for name in sorted(by_name)]


def export_flashcards_to_preview(
    *,
    preview_root: Path = DEFAULT_PREVIEW_ROOT,
    english_dir: Path = DEFAULT_ENGLISH_DIR,
    extra_dir: Path | None = DEFAULT_EXTRA_DIR,
    export_audio: bool = True,
    workers: int = 6,
) -> dict[str, Any]:
    """Export all KEP1 packs to `<preview_root>/media_assets/flashcards/` and manifest."""
    preview_root = Path(preview_root).resolve()
    media_dir = preview_root / "media_assets"
    flashcards_dir = media_dir / "flashcards"
    flashcards_dir.mkdir(parents=True, exist_ok=True)

    kep_files = discover_kep_files(english_dir, extra_dir)
    if not kep_files:
        raise FileNotFoundError(f"No .kep packs found in {english_dir} or {extra_dir}")

    pack_meta_map, word_meta_map = _build_catalogue_index()
    words_by_slug: dict[str, dict[str, dict[str, str]]] = {}
    for (slug, w_low), info in word_meta_map.items():
        words_by_slug.setdefault(slug, {})[w_low] = info

    tasks: list[tuple[str, str, dict[str, Any], dict[str, dict[str, str]], bool]] = []
    for kp in kep_files:
        # Peek header slug quickly
        raw_head = kp.read_bytes()[:64]
        slug = raw_head[16:40].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
        tasks.append((str(kp), str(flashcards_dir), pack_meta_map.get(slug, {}), words_by_slug.get(slug, {}), export_audio))

    results: list[dict[str, Any]] = []
    if workers > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=min(workers, len(tasks))) as pool:
            results = list(pool.map(_export_single_pack, tasks))
    else:
        results = [_export_single_pack(t) for t in tasks]

    results.sort(key=lambda r: (r["pack"]["order"], r["pack"]["pack_id"]))
    packs = [r["pack"] for r in results]
    cards: list[dict[str, Any]] = []
    for r in results:
        cards.extend(r["cards"])

    group_counts: dict[str, int] = {}
    for c in cards:
        g = c["art_group"]
        group_counts[g] = group_counts.get(g, 0) + 1

    manifest = {
        "schema": "tuantuan_v18_flashcards_preview_v1",
        "total_packs": len(packs),
        "total_cards": len(cards),
        "total_v18_new": sum(1 for c in cards if c["is_v18_new"]),
        "group_counts": group_counts,
        "packs": packs,
        "cards": cards,
    }
    manifest_path = media_dir / "flashcards_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Also sync updated english_500_manifest.json if present in english_dir.
    src_eng_manifest = english_dir / "english_500_manifest.json"
    dst_eng_dir = media_dir / "english"
    if src_eng_manifest.is_file() and dst_eng_dir.is_dir():
        dst_eng_manifest = dst_eng_dir / "english_500_manifest.json"
        src_data = json.loads(src_eng_manifest.read_text(encoding="utf-8"))
        if dst_eng_manifest.is_file():
            old_data = json.loads(dst_eng_manifest.read_text(encoding="utf-8"))
            if "audition_samples" in old_data and "audition_samples" not in src_data:
                src_data["audition_samples"] = old_data["audition_samples"]
        dst_eng_manifest.write_text(json.dumps(src_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "manifest": str(manifest_path),
        "total_packs": len(packs),
        "total_cards": len(cards),
        "total_v18_new": manifest["total_v18_new"],
        "group_counts": group_counts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview-root", type=Path, default=DEFAULT_PREVIEW_ROOT)
    parser.add_argument("--english-dir", type=Path, default=DEFAULT_ENGLISH_DIR)
    parser.add_argument("--extra-dir", type=Path, default=DEFAULT_EXTRA_DIR)
    parser.add_argument("--no-audio", action="store_true", help="Skip decoding IMA ADPCM audio clips to WAV")
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args(argv)

    summary = export_flashcards_to_preview(
        preview_root=args.preview_root,
        english_dir=args.english_dir,
        extra_dir=args.extra_dir,
        export_audio=not args.no_audio,
        workers=args.workers,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
