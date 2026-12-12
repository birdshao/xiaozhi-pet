"""Unit tests for KEP1 English pack builder, parser, catalogue, and 24 kHz IMA ADPCM codec."""
from __future__ import annotations

import math
import struct
import unittest

from PIL import Image

from tools.build_english_media import ART_ROOT, render_art_pair
from tools.english_500_catalogue import CATEGORIES, validate_catalogue
from tools.english_pack import (
    CARD_BYTES,
    CODEC_IMA_ADPCM,
    CODEC_PCM16,
    HERO_BYTES,
    TITLE_ZH_BYTES,
    WORD_ZH_BYTES,
    KepWordInput,
    build_kep_pack,
    decode_ima_adpcm,
    encode_ima_adpcm,
    parse_kep_pack,
)


def _sine_pcm16(freq_hz: float = 440.0, seconds: float = 0.25, rate: int = 24000) -> bytes:
    n = int(rate * seconds)
    samples = [int(round(14000.0 * math.sin(2.0 * math.pi * freq_hz * i / rate))) for i in range(n)]
    return struct.pack(f"<{n}h", *samples)


class TestEnglishPack(unittest.TestCase):
    def test_catalogue_500_words_invariants(self) -> None:
        tw, tu, errs = validate_catalogue(None)
        self.assertEqual(len(CATEGORIES), 15)
        self.assertEqual(tu, 54)
        self.assertEqual(tw, 540)
        self.assertEqual(len(CATEGORIES[0].words), 80)
        self.assertEqual(CATEGORIES[0].cover_art, "img:animals/lion.png")
        self.assertEqual(errs, [])

        def _resolve_img(spec: str) -> Path:
            rel = spec[4:]
            if rel.startswith("game/"):
                return ART_ROOT.parent / "game_art" / rel[5:]
            return ART_ROOT / rel

        img_word_specs: list[str] = []
        for cat in CATEGORIES:
            for field in (cat.title_en, cat.title_zh, cat.intro_en):
                self.assertNotIn("\u00b7", field)
            if cat.cover_art.startswith("img:"):
                cover_path = _resolve_img(cat.cover_art)
                self.assertTrue(cover_path.is_file(), f"Missing cover art: {cover_path}")
            for w in cat.words:
                for field in (w.word_en, w.word_zh, w.sub_en, w.phrase_en, w.quiz_en):
                    self.assertNotIn("\u00b7", field)
                if w.art.startswith("img:"):
                    img_word_specs.append(w.art)

        self.assertGreaterEqual(len(img_word_specs), 480)
        for spec in set(img_word_specs):
            png_path = _resolve_img(spec)
            self.assertTrue(png_path.is_file(), f"Missing PNG: {png_path}")
            with Image.open(png_path) as im:
                self.assertEqual(im.format, "PNG")
                im.load()
                self.assertGreater(im.width, 0)
                self.assertGreater(im.height, 0)

    def test_render_art_pair_img_spec(self) -> None:
        cache: dict[str, tuple[bytes, bytes]] = {}
        hero, card = render_art_pair("img:animals/lion.png", None, cache)  # type: ignore[arg-type]
        self.assertEqual(len(hero), HERO_BYTES)
        self.assertEqual(len(card), CARD_BYTES)
        self.assertTrue(any(hero), "Rendered hero 1-bit bitmap should contain black ink")
        self.assertTrue(any(card), "Rendered card 1-bit bitmap should contain black ink")
        # Cache hit returns identical pair
        hero2, card2 = render_art_pair("img:animals/lion.png", None, cache)  # type: ignore[arg-type]
        self.assertEqual((hero2, card2), (hero, card))

    def test_ima_adpcm_roundtrip_snr(self) -> None:
        pcm = _sine_pcm16(440.0, 0.25)
        encoded, count = encode_ima_adpcm(pcm)
        self.assertEqual(count, len(pcm) // 2)
        self.assertLessEqual(len(encoded), len(pcm) // 4 + 8)
        decoded = decode_ima_adpcm(encoded, count)
        self.assertEqual(len(decoded), len(pcm))
        orig = struct.unpack(f"<{count}h", pcm)
        rec = struct.unpack(f"<{count}h", decoded)
        sig_pow = sum(x * x for x in orig)
        err_pow = sum((a - b) * (a - b) for a, b in zip(orig, rec))
        snr_db = 10.0 * math.log10(sig_pow / max(1, err_pow))
        self.assertGreater(snr_db, 32.0)

    def test_kep1_build_parse_and_tamper_detection(self) -> None:
        pcm_en = _sine_pcm16(523.25, 0.15)
        pcm_zh = _sine_pcm16(659.25, 0.10)
        pcm_qz = _sine_pcm16(783.99, 0.12)
        words = [
            KepWordInput(
                word_en=f"Word{i}",
                sub_en=f"A happy word {i}!",
                zh_w=64,
                hero_bits=bytes([0xAA]) * HERO_BYTES,
                card_bits=bytes([0x55]) * CARD_BYTES,
                zh_bits=bytes([0xF0]) * WORD_ZH_BYTES,
                en_pcm16=pcm_en,
                zh_pcm16=pcm_zh,
                quiz_pcm16=pcm_qz,
            )
            for i in range(10)
        ]
        for codec in (CODEC_IMA_ADPCM, CODEC_PCM16):
            blob = build_kep_pack(
                category_order=1,
                slug="animals",
                title_en="Animals",
                title_zh_w=92,
                title_zh_bits=bytes([0x0F]) * TITLE_ZH_BYTES,
                cover_hero_bits=bytes([0xCC]) * HERO_BYTES,
                cover_card_bits=bytes([0x33]) * CARD_BYTES,
                intro_pcm16=pcm_en,
                cue_pcm16s=[pcm_zh] * 5,
                words=words,
                audio_codec=codec,
                revision=2,
            )
            parsed = parse_kep_pack(blob, verify_payloads=True)
            self.assertEqual(parsed["slug"], "animals")
            self.assertEqual(parsed["title_en"], "Animals")
            self.assertEqual(parsed["word_count"], 10)
            self.assertEqual(parsed["audio_codec"], codec)
            self.assertEqual(parsed["words"][0]["word_en"], "Word0")
            self.assertEqual(parsed["words"][9]["sub_en"], "A happy word 9!")

            bad_hdr = bytearray(blob)
            bad_hdr[20] ^= 0x01
            with self.assertRaises(ValueError):
                parse_kep_pack(bytes(bad_hdr))

            bad_pay = bytearray(blob)
            bad_pay[-16] ^= 0x80
            with self.assertRaises(ValueError):
                parse_kep_pack(bytes(bad_pay))


if __name__ == "__main__":
    unittest.main()
