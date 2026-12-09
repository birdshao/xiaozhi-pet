"""Unit tests for v16 Hanzi Pictograms (16) and Tang Poetry (17) KEP1 packs."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import build_hanzi_poetry_packs as builder  # noqa: E402
from tools.english_pack import (  # noqa: E402
    CARD_BYTES,
    CODEC_IMA_ADPCM,
    HEADER_BYTES,
    HERO_BYTES,
    MAGIC,
    TITLE_ZH_BYTES,
    WORD_ZH_BYTES,
    decode_ima_adpcm,
    parse_kep_pack,
)


def _bit_ink_ratio(packed: bytes) -> float:
    bits = np.unpackbits(np.frombuffer(packed, dtype=np.uint8), bitorder="big")
    return float(bits.mean())


def _assert_valid_adpcm_slice(data: bytes, sl: dict, label: str) -> None:
    assert sl["bytes"] >= 4, f"{label}: expected >=4 ADPCM bytes"
    assert sl["samples"] >= 240, f"{label}: expected >=240 audio samples"
    raw = data[sl["offset"] : sl["offset"] + sl["bytes"]]
    pcm = decode_ima_adpcm(raw, sl["samples"])
    assert len(pcm) == sl["samples"] * 2, f"{label}: decoded PCM byte length mismatch"
    arr = np.frombuffer(pcm, dtype=np.int16)
    assert int(np.max(np.abs(arr))) > 100, f"{label}: decoded audio appears silent"


def test_dataset_counts_uniqueness_and_ascii_limits() -> None:
    assert len(builder.HANZI_CARDS) == 30
    assert len(builder.POETRY_CARDS) == 20
    assert builder.validate_datasets() == []

    hanzi_keys = [c.key for c in builder.HANZI_CARDS]
    hanzi_chars = [c.char for c in builder.HANZI_CARDS]
    assert len(set(hanzi_keys)) == 30
    assert len(set(hanzi_chars)) == 30

    poetry_keys = [p.key for p in builder.POETRY_CARDS]
    poetry_titles = [p.title_zh for p in builder.POETRY_CARDS]
    assert len(set(poetry_keys)) == 20
    assert len(set(poetry_titles)) == 20

    for idx, card in enumerate(builder.HANZI_CARDS):
        en_raw = card.word_en.encode("ascii")
        sub_raw = card.sub_en.encode("ascii")
        assert 1 <= len(en_raw) <= 23, f"hanzi[{idx}] word_en len={len(en_raw)}"
        assert 1 <= len(sub_raw) <= 39, f"hanzi[{idx}] sub_en len={len(sub_raw)}"

    for idx, poem in enumerate(builder.POETRY_CARDS):
        en_raw = poem.word_en.encode("ascii")
        sub_raw = poem.sub_en.encode("ascii")
        assert 1 <= len(en_raw) <= 23, f"poetry[{idx}] word_en len={len(en_raw)}"
        assert 1 <= len(sub_raw) <= 39, f"poetry[{idx}] sub_en len={len(sub_raw)}"


def test_no_forbidden_middle_dot_in_sources() -> None:
    forbidden = chr(0x00B7)
    root = Path(__file__).resolve().parent.parent
    for rel in ("tools/build_hanzi_poetry_packs.py", "tests/test_v16_hanzi_poetry_packs.py"):
        text = (root / rel).read_text(encoding="utf-8")
        assert forbidden not in text, f"Forbidden middle dot found in {rel}"


def test_build_offline_kep1_packs_full_validation(tmp_path: Path) -> None:
    summary = builder.build_packs(
        out_dir=tmp_path,
        cache_dir=tmp_path / "cache",
        offline=True,
    )
    assert summary["offline"] is True
    assert summary["fallback_clips"] == 0
    assert len(summary["packs"]) == 2

    expected_specs = [
        (builder.HANZI_FILENAME, 16, "hanzi_nature", "Hanzi Pictograms", 30),
        (builder.POETRY_FILENAME, 17, "poetry_classics", "Tang Poetry", 20),
    ]

    for fname, exp_order, exp_slug, exp_title, exp_count in expected_specs:
        path = tmp_path / fname
        assert path.is_file(), f"Missing output pack: {path}"
        blob = path.read_bytes()
        assert blob[:4] == MAGIC

        parsed = parse_kep_pack(blob, verify_payloads=True)
        assert parsed["category_order"] == exp_order
        assert parsed["slug"] == exp_slug
        assert parsed["title_en"] == exp_title
        assert parsed["word_count"] == exp_count
        assert parsed["audio_codec"] == CODEC_IMA_ADPCM
        assert parsed["title_zh_w"] > 0

        # Cover bitmaps ink ratio check
        cover_hero_off = HEADER_BYTES + 4 + TITLE_ZH_BYTES
        cover_card_off = cover_hero_off + HERO_BYTES
        cover_hero_ink = _bit_ink_ratio(blob[cover_hero_off : cover_hero_off + HERO_BYTES])
        cover_card_ink = _bit_ink_ratio(blob[cover_card_off : cover_card_off + CARD_BYTES])
        assert 0.02 <= cover_hero_ink <= 0.85, f"{fname} cover_hero ink={cover_hero_ink:.4f}"
        assert 0.02 <= cover_card_ink <= 0.85, f"{fname} cover_card ink={cover_card_ink:.4f}"

        # Intro + 5 cue ADPCM slices
        _assert_valid_adpcm_slice(blob, parsed["intro"], f"{fname}:intro")
        assert len(parsed["cues"]) == 5
        for c_idx, cue in enumerate(parsed["cues"]):
            _assert_valid_adpcm_slice(blob, cue, f"{fname}:cue[{c_idx}]")

        # Per-word art & audio checks
        for w_idx, w in enumerate(parsed["words"]):
            assert w["zh_w"] > 0
            art_off = w["art_offset"]
            hero_bits = blob[art_off : art_off + HERO_BYTES]
            card_bits = blob[art_off + HERO_BYTES : art_off + HERO_BYTES + CARD_BYTES]
            zh_bits = blob[art_off + HERO_BYTES + CARD_BYTES : art_off + HERO_BYTES + CARD_BYTES + WORD_ZH_BYTES]

            hero_ink = _bit_ink_ratio(hero_bits)
            card_ink = _bit_ink_ratio(card_bits)
            zh_ink = _bit_ink_ratio(zh_bits)
            assert 0.02 <= hero_ink <= 0.85, f"{fname}[{w_idx}] {w['word_en']} hero ink={hero_ink:.4f}"
            assert 0.02 <= card_ink <= 0.85, f"{fname}[{w_idx}] {w['word_en']} card ink={card_ink:.4f}"
            assert zh_ink > 0.005, f"{fname}[{w_idx}] {w['word_en']} zh_bits blank ({zh_ink:.4f})"

            _assert_valid_adpcm_slice(blob, w["en_clip"], f"{fname}[{w_idx}].en")
            _assert_valid_adpcm_slice(blob, w["zh_clip"], f"{fname}[{w_idx}].zh")
            _assert_valid_adpcm_slice(blob, w["quiz_clip"], f"{fname}[{w_idx}].quiz")

        # CRC tamper detection on both header and payload
        bad_hdr = bytearray(blob)
        bad_hdr[12] ^= 0x01
        try:
            parse_kep_pack(bytes(bad_hdr), verify_payloads=True)
            raise AssertionError(f"{fname}: tampered header should fail CRC")
        except ValueError:
            pass

        bad_pay = bytearray(blob)
        bad_pay[-8] ^= 0x40
        try:
            parse_kep_pack(bytes(bad_pay), verify_payloads=True)
            raise AssertionError(f"{fname}: tampered payload should fail CRC")
        except ValueError:
            pass


def test_cli_offline_entrypoint(tmp_path: Path) -> None:
    rc = builder.main(["--out", str(tmp_path), "--cache-dir", str(tmp_path / "cache"), "--offline"])
    assert rc == 0
    assert (tmp_path / builder.HANZI_FILENAME).is_file()
    assert (tmp_path / builder.POETRY_FILENAME).is_file()

    # Verify offline chime is valid 16-bit LE PCM
    pcm = builder.synthesize_offline_chime_pcm16("test-chime", duration_s=0.1)
    assert len(pcm) % 2 == 0
    samples = struct.unpack(f"<{len(pcm) // 2}h", pcm)
    assert max(abs(s) for s in samples) > 500
