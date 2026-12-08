"""KEP1 binary pack builder, parser, and 24 kHz 4-bit IMA ADPCM codec.

Layout (little-endian, max 16 MiB per pack, max 200 words / 20 units per pack):
  [0..63]         Header (64 B):
                    magic[4]="KEP1", version=1 (u16), category_order (u16),
                    word_count (u16), audio_codec (u16: 0=PCM16, 1=IMA_ADPCM),
                    revision (u32), slug[24], title_en[24]
  [64..8447]      Category Visual & Cue Header (8384 B):
                    title_zh_w (u16), reserved0 (u16),
                    title_zh_bits[480] (160x24 1-bit MSB-first, bit 1 = ink),
                    cover_hero_bits[5760] (240x192 1-bit MSB-first, bit 1 = ink),
                    cover_card_bits[2016] (144x112 1-bit MSB-first, bit 1 = ink),
                    intro_clip (EngAudioSlice 16 B),
                    cue_clips[5] (5 x 16 B = 80 B),
                    pad[24], directory_crc32 (u32)
  [8448..]        Word Table (word_count x 128 B):
                    word_en[24], sub_en[40], zh_w (u16), flags (u16),
                    art_offset (u32), art_crc32 (u32), reserved1 (u32),
                    en_clip (16 B), zh_clip (16 B), quiz_clip (16 B)
  [payload..]     4-byte aligned visual blocks (8352 B each) and audio payloads.
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from typing import Sequence

MAGIC = b"KEP1"
VERSION = 1
SAMPLE_RATE = 24000
CODEC_PCM16 = 0
CODEC_IMA_ADPCM = 1

MAX_WORDS = 200
MAX_PACK_BYTES = 16 * 1024 * 1024

TITLE_ZH_W = 160
TITLE_ZH_H = 24
TITLE_ZH_BYTES = (TITLE_ZH_W // 8) * TITLE_ZH_H  # 480

WORD_ZH_W = 192
WORD_ZH_H = 24
WORD_ZH_BYTES = (WORD_ZH_W // 8) * WORD_ZH_H  # 576

HERO_W = 240
HERO_H = 192
HERO_BYTES = (HERO_W // 8) * HERO_H  # 5760

CARD_W = 144
CARD_H = 112
CARD_BYTES = (CARD_W // 8) * CARD_H  # 2016

WORD_ART_BYTES = HERO_BYTES + CARD_BYTES + WORD_ZH_BYTES  # 8352

HEADER_FMT = "<4sHHHHI24s24s"
HEADER_BYTES = struct.calcsize(HEADER_FMT)  # 64
assert HEADER_BYTES == 64

SLICE_FMT = "<IIII"
SLICE_BYTES = struct.calcsize(SLICE_FMT)  # 16

CAT_META_PREFIX_FMT = f"<HH{TITLE_ZH_BYTES}s{HERO_BYTES}s{CARD_BYTES}s"
CAT_META_BYTES = 8384
DIRECTORY_OFFSET = HEADER_BYTES + CAT_META_BYTES  # 8448
assert DIRECTORY_OFFSET == 8448

WORD_REC_FMT = "<24s40sHHIII16s16s16s"
WORD_REC_BYTES = struct.calcsize(WORD_REC_FMT)  # 128
assert WORD_REC_BYTES == 128

IMA_INDEX_TABLE: tuple[int, ...] = (
    -1, -1, -1, -1, 2, 4, 6, 8,
    -1, -1, -1, -1, 2, 4, 6, 8,
)

IMA_STEP_TABLE: tuple[int, ...] = (
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17,
    19, 21, 23, 25, 28, 31, 34, 37, 41, 45,
    50, 55, 60, 66, 73, 80, 88, 97, 107, 118,
    130, 143, 157, 173, 190, 209, 230, 253, 279, 307,
    337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
    876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066,
    2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358,
    5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899,
    15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767,
)


def encode_ima_adpcm(pcm16_bytes: bytes) -> tuple[bytes, int]:
    """Encode 16-bit signed LE mono PCM into 4-bit IMA ADPCM (4-byte header + nibbles)."""
    if len(pcm16_bytes) % 2 != 0:
        pcm16_bytes = pcm16_bytes + b"\x00"
    n = len(pcm16_bytes) // 2
    if n == 0:
        return b"", 0
    samples = struct.unpack(f"<{n}h", pcm16_bytes)
    predictor = samples[0]
    step_index = 0
    out = bytearray(4 + (n // 2))
    struct.pack_into("<hBB", out, 0, predictor, step_index, 0)
    out_idx = 4
    low_nibble = True
    cur_byte = 0
    step_table = IMA_STEP_TABLE
    index_table = IMA_INDEX_TABLE

    for i in range(1, n):
        s = samples[i]
        diff = s - predictor
        sign = 0
        if diff < 0:
            sign = 8
            diff = -diff
        step = step_table[step_index]
        code = 0
        vpdiff = step >> 3
        if diff >= step:
            code |= 4
            diff -= step
            vpdiff += step
        step >>= 1
        if diff >= step:
            code |= 2
            diff -= step
            vpdiff += step
        step >>= 1
        if diff >= step:
            code |= 1
            vpdiff += step
        if sign:
            predictor -= vpdiff
        else:
            predictor += vpdiff
        if predictor > 32767:
            predictor = 32767
        elif predictor < -32768:
            predictor = -32768
        code |= sign
        step_index += index_table[code]
        if step_index < 0:
            step_index = 0
        elif step_index > 88:
            step_index = 88

        if low_nibble:
            cur_byte = code & 0x0F
            low_nibble = False
        else:
            out[out_idx] = cur_byte | ((code & 0x0F) << 4)
            out_idx += 1
            low_nibble = True

    if not low_nibble:
        out[out_idx] = cur_byte
        out_idx += 1
    return bytes(out[:out_idx]), n


def decode_ima_adpcm(data: bytes, sample_count: int) -> bytes:
    """Decode 4-bit IMA ADPCM payload back to signed 16-bit LE mono PCM."""
    if sample_count == 0 or len(data) < 4:
        return b""
    predictor, step_index, _ = struct.unpack_from("<hBB", data, 0)
    if step_index > 88:
        step_index = 88
    out = [0] * sample_count
    out[0] = predictor
    step_table = IMA_STEP_TABLE
    index_table = IMA_INDEX_TABLE
    byte_idx = 4
    low_nibble = True
    cur_byte = 0

    for i in range(1, sample_count):
        if low_nibble:
            if byte_idx >= len(data):
                break
            cur_byte = data[byte_idx]
            byte_idx += 1
            code = cur_byte & 0x0F
            low_nibble = False
        else:
            code = (cur_byte >> 4) & 0x0F
            low_nibble = True

        step = step_table[step_index]
        vpdiff = step >> 3
        if code & 4:
            vpdiff += step
        if code & 2:
            vpdiff += step >> 1
        if code & 1:
            vpdiff += step >> 2
        if code & 8:
            predictor -= vpdiff
        else:
            predictor += vpdiff
        if predictor > 32767:
            predictor = 32767
        elif predictor < -32768:
            predictor = -32768
        step_index += index_table[code]
        if step_index < 0:
            step_index = 0
        elif step_index > 88:
            step_index = 88
        out[i] = predictor

    return struct.pack(f"<{sample_count}h", *out)


def _encode_ascii_field(text: str, length: int, name: str) -> bytes:
    raw = text.encode("ascii")
    if len(raw) >= length:
        raise ValueError(f"{name} too long ({len(raw)} >= {length}): {text!r}")
    return raw + b"\x00" * (length - len(raw))


@dataclass(frozen=True)
class KepWordInput:
    word_en: str
    sub_en: str
    zh_w: int
    hero_bits: bytes
    card_bits: bytes
    zh_bits: bytes
    en_pcm16: bytes
    zh_pcm16: bytes
    quiz_pcm16: bytes
    flags: int = 0


def _encode_audio(pcm16: bytes, codec: int) -> tuple[bytes, int]:
    if not pcm16:
        return b"", 0
    if codec == CODEC_IMA_ADPCM:
        return encode_ima_adpcm(pcm16)
    if codec == CODEC_PCM16:
        if len(pcm16) % 2 != 0:
            pcm16 = pcm16 + b"\x00"
        return pcm16, len(pcm16) // 2
    raise ValueError(f"Unsupported audio codec: {codec}")


def build_kep_pack(
    *,
    category_order: int,
    slug: str,
    title_en: str,
    title_zh_w: int,
    title_zh_bits: bytes,
    cover_hero_bits: bytes,
    cover_card_bits: bytes,
    intro_pcm16: bytes,
    cue_pcm16s: Sequence[bytes],
    words: Sequence[KepWordInput],
    audio_codec: int = CODEC_IMA_ADPCM,
    revision: int = 1,
) -> bytes:
    """Serialize a category into a CRC32-verified KEP1 binary pack."""
    if not 1 <= len(words) <= MAX_WORDS:
        raise ValueError(f"word_count must be 1..{MAX_WORDS}, got {len(words)}")
    if len(cue_pcm16s) != 5:
        raise ValueError(f"Expected 5 cue clips, got {len(cue_pcm16s)}")
    if len(title_zh_bits) != TITLE_ZH_BYTES:
        raise ValueError(f"title_zh_bits must be {TITLE_ZH_BYTES} B")
    if len(cover_hero_bits) != HERO_BYTES:
        raise ValueError(f"cover_hero_bits must be {HERO_BYTES} B")
    if len(cover_card_bits) != CARD_BYTES:
        raise ValueError(f"cover_card_bits must be {CARD_BYTES} B")
    if not 0 <= title_zh_w <= TITLE_ZH_W:
        raise ValueError(f"title_zh_w out of range: {title_zh_w}")

    header = struct.pack(
        HEADER_FMT,
        MAGIC,
        VERSION,
        category_order,
        len(words),
        audio_codec,
        revision,
        _encode_ascii_field(slug, 24, "slug"),
        _encode_ascii_field(title_en, 24, "title_en"),
    )

    payload_base = DIRECTORY_OFFSET + len(words) * WORD_REC_BYTES
    payload = bytearray()

    def append_blob(blob: bytes) -> tuple[int, int, int]:
        if not blob:
            return 0, 0, 0
        off = payload_base + len(payload)
        crc = zlib.crc32(blob) & 0xFFFFFFFF
        payload.extend(blob)
        pad = (-len(payload)) & 3
        if pad:
            payload.extend(b"\x00" * pad)
        return off, len(blob), crc

    def append_audio(pcm16: bytes) -> bytes:
        encoded, samples = _encode_audio(pcm16, audio_codec)
        if not encoded or samples == 0:
            return struct.pack(SLICE_FMT, 0, 0, 0, 0)
        off, nbytes, crc = append_blob(encoded)
        return struct.pack(SLICE_FMT, off, nbytes, samples, crc)

    intro_slice = append_audio(intro_pcm16)
    cue_slices = b"".join(append_audio(c) for c in cue_pcm16s)

    word_table = bytearray()
    for w in words:
        if len(w.hero_bits) != HERO_BYTES or len(w.card_bits) != CARD_BYTES or len(w.zh_bits) != WORD_ZH_BYTES:
            raise ValueError(f"Invalid bitmap dimensions for {w.word_en!r}")
        if not 0 <= w.zh_w <= WORD_ZH_W:
            raise ValueError(f"zh_w out of range for {w.word_en!r}: {w.zh_w}")
        art_blob = w.hero_bits + w.card_bits + w.zh_bits
        art_off, art_len, art_crc = append_blob(art_blob)
        assert art_len == WORD_ART_BYTES
        en_sl = append_audio(w.en_pcm16)
        zh_sl = append_audio(w.zh_pcm16)
        qz_sl = append_audio(w.quiz_pcm16)
        word_table.extend(
            struct.pack(
                WORD_REC_FMT,
                _encode_ascii_field(w.word_en, 24, "word_en"),
                _encode_ascii_field(w.sub_en, 40, "sub_en"),
                w.zh_w,
                w.flags,
                art_off,
                art_crc,
                0,
                en_sl,
                zh_sl,
                qz_sl,
            )
        )

    cat_prefix = struct.pack(
        CAT_META_PREFIX_FMT,
        title_zh_w,
        0,
        title_zh_bits,
        cover_hero_bits,
        cover_card_bits,
    )
    cat_body_before_crc = cat_prefix + intro_slice + cue_slices + (b"\x00" * 24)
    assert HEADER_BYTES + len(cat_body_before_crc) + 4 == DIRECTORY_OFFSET

    dir_crc = zlib.crc32(header)
    dir_crc = zlib.crc32(cat_body_before_crc, dir_crc)
    dir_crc = zlib.crc32(word_table, dir_crc) & 0xFFFFFFFF

    result = header + cat_body_before_crc + struct.pack("<I", dir_crc) + bytes(word_table) + bytes(payload)
    if len(result) > MAX_PACK_BYTES:
        raise ValueError(f"KEP1 pack exceeds {MAX_PACK_BYTES} B limit: {len(result)} B")
    return result


def parse_kep_pack(data: bytes, *, verify_payloads: bool = True) -> dict:
    """Validate and parse a KEP1 binary pack."""
    if len(data) < DIRECTORY_OFFSET or len(data) > MAX_PACK_BYTES:
        raise ValueError(f"Invalid KEP1 size: {len(data)}")
    magic, version, cat_order, word_count, codec, revision, slug_b, title_b = struct.unpack_from(
        HEADER_FMT, data, 0
    )
    if magic != MAGIC:
        raise ValueError(f"Bad KEP1 magic: {magic!r}")
    if version != VERSION:
        raise ValueError(f"Unsupported KEP1 version: {version}")
    if not 1 <= word_count <= MAX_WORDS:
        raise ValueError(f"Invalid KEP1 word_count: {word_count}")
    if codec not in (CODEC_PCM16, CODEC_IMA_ADPCM):
        raise ValueError(f"Unsupported KEP1 codec: {codec}")

    table_end = DIRECTORY_OFFSET + word_count * WORD_REC_BYTES
    if len(data) < table_end:
        raise ValueError("Truncated KEP1 word table")

    stored_dir_crc = struct.unpack_from("<I", data, DIRECTORY_OFFSET - 4)[0]
    calc_crc = zlib.crc32(data[: DIRECTORY_OFFSET - 4])
    calc_crc = zlib.crc32(data[DIRECTORY_OFFSET:table_end], calc_crc) & 0xFFFFFFFF
    if calc_crc != stored_dir_crc:
        raise ValueError(f"KEP1 directory CRC mismatch: {calc_crc:#x} != {stored_dir_crc:#x}")

    title_zh_w = struct.unpack_from("<H", data, HEADER_BYTES)[0]
    if title_zh_w > TITLE_ZH_W:
        raise ValueError(f"Invalid title_zh_w: {title_zh_w}")

    def check_slice(off: int, nbytes: int, samples: int, crc: int, label: str) -> dict:
        if nbytes == 0 and samples == 0:
            return {"offset": 0, "bytes": 0, "samples": 0, "crc": 0}
        if off < table_end or off + nbytes > len(data):
            raise ValueError(f"{label} audio slice out of range")
        if codec == CODEC_IMA_ADPCM and nbytes < 4:
            raise ValueError(f"{label} ADPCM slice too small")
        if verify_payloads:
            actual = zlib.crc32(data[off : off + nbytes]) & 0xFFFFFFFF
            if actual != crc:
                raise ValueError(f"{label} audio CRC mismatch")
        return {"offset": off, "bytes": nbytes, "samples": samples, "crc": crc}

    intro_off = HEADER_BYTES + 4 + TITLE_ZH_BYTES + HERO_BYTES + CARD_BYTES
    intro = check_slice(*struct.unpack_from(SLICE_FMT, data, intro_off), "intro")
    cues = []
    for i in range(5):
        cues.append(
            check_slice(*struct.unpack_from(SLICE_FMT, data, intro_off + (i + 1) * SLICE_BYTES), f"cue[{i}]")
        )

    words = []
    for i in range(word_count):
        rec_off = DIRECTORY_OFFSET + i * WORD_REC_BYTES
        word_b, sub_b, zh_w, flags, art_off, art_crc, _r1, en_b, zh_b, qz_b = struct.unpack_from(
            WORD_REC_FMT, data, rec_off
        )
        if zh_w > WORD_ZH_W:
            raise ValueError(f"word[{i}] zh_w out of range: {zh_w}")
        if art_off < table_end or art_off + WORD_ART_BYTES > len(data):
            raise ValueError(f"word[{i}] art out of range")
        if verify_payloads:
            actual_art_crc = zlib.crc32(data[art_off : art_off + WORD_ART_BYTES]) & 0xFFFFFFFF
            if actual_art_crc != art_crc:
                raise ValueError(f"word[{i}] art CRC mismatch")
        words.append(
            {
                "word_en": word_b.split(b"\x00", 1)[0].decode("ascii"),
                "sub_en": sub_b.split(b"\x00", 1)[0].decode("ascii"),
                "zh_w": zh_w,
                "flags": flags,
                "art_offset": art_off,
                "en_clip": check_slice(*struct.unpack(SLICE_FMT, en_b), f"word[{i}].en"),
                "zh_clip": check_slice(*struct.unpack(SLICE_FMT, zh_b), f"word[{i}].zh"),
                "quiz_clip": check_slice(*struct.unpack(SLICE_FMT, qz_b), f"word[{i}].quiz"),
            }
        )

    return {
        "version": version,
        "category_order": cat_order,
        "word_count": word_count,
        "audio_codec": codec,
        "revision": revision,
        "slug": slug_b.split(b"\x00", 1)[0].decode("ascii"),
        "title_en": title_b.split(b"\x00", 1)[0].decode("ascii"),
        "title_zh_w": title_zh_w,
        "intro": intro,
        "cues": cues,
        "words": words,
    }
