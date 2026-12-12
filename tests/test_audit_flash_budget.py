"""Unit tests for V22 Phase A Flash & DIRAM .bss budget auditor."""
from __future__ import annotations

import unittest

from tools.audit_flash_budget import OTA1_LIMIT_BYTES, evaluate_budget, parse_map_budget

SAMPLE_MAP = """
 .bss.g_small_state
                0x3fca1000      0x100 esp-idf/kid_app/libkid_app.a(pet_engine.cc.obj)
 .bss._ZZN7kid_app8TheBanksEvE5banks
                0x3fca2000     0x5544 esp-idf/kid_app/libkid_app.a(play_content.cc.obj)
 .rodata.kGameSprites
                0x3c100000     0xb7ef esp-idf/kid_app/libkid_app.a(scene_model.cc.obj)
 .text.DrawPet  0x42001000     0x2000 esp-idf/kid_app/libkid_app.a(scene_model.cc.obj)
 .bss.wifi_buf  0x3fcb0000     0x4000 esp-idf/esp_wifi/libnet80211.a(wl.o)
"""


class AuditFlashBudgetTests(unittest.TestCase):
    def test_parses_kid_bss_and_rodata_separately_from_other_archives(self):
        summary = parse_map_budget(SAMPLE_MAP)
        self.assertEqual(summary["kid_bss_total"], 0x100 + 0x5544)
        self.assertEqual(summary["kid_rodata_total"], 0xB7EF)
        self.assertEqual(summary["kid_text_total"], 0x2000)
        self.assertEqual(summary["top_kid_bss"][0]["size"], 0x5544)

    def test_evaluate_budget_catches_bss_and_flash_regressions(self):
        summary = parse_map_budget(SAMPLE_MAP)
        failures = evaluate_budget(
            summary,
            bin_size=OTA1_LIMIT_BYTES - 100_000,
            max_kid_bss=8192,
            min_free_flash=262144,
        )
        self.assertEqual(len(failures), 2)
        self.assertTrue(any(".bss" in msg for msg in failures))
        self.assertTrue(any("ota_1 free flash" in msg for msg in failures))

    def test_evaluate_budget_passes_when_within_limits(self):
        clean = parse_map_budget(
            " .bss.ok 0x3fca1000 0x400 esp-idf/kid_app/libkid_app.a(pet.cc.obj)\n"
        )
        self.assertEqual(
            evaluate_budget(clean, bin_size=OTA1_LIMIT_BYTES - 350_000),
            [],
        )


if __name__ == "__main__":
    unittest.main()
