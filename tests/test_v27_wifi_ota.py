from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from scripts.p3_server_overlay import overlay_ota_handler
from tools.local_idf_build import patch_project_ver, resolve_firmware_version
from tools.ota_publish import APP_DESC_MAGIC, MAX_APP_BYTES, inspect_firmware_binary

ROOT = Path(__file__).resolve().parents[1]


def _make_fake_esp_app(version: str = "2.6.0", size: int = 300 * 1024, magic: int = 0xE9) -> bytes:
    buf = bytearray(size)
    buf[0] = magic
    buf[32:36] = APP_DESC_MAGIC
    vbytes = version.encode("ascii")
    buf[32 + 16 : 32 + 16 + len(vbytes)] = vbytes
    pbytes = b"xiaozhi"
    buf[32 + 48 : 32 + 48 + len(pbytes)] = pbytes
    return bytes(buf)


class WifiOtaTests(unittest.TestCase):
    def test_firmware_version_file_and_cmake_patch(self):
        ver = resolve_firmware_version(ROOT)
        self.assertRegex(ver, r"^\d+\.\d+\.\d+$")
        self.assertEqual(resolve_firmware_version(ROOT, "2.6.1"), "2.6.1")
        with self.assertRaises(ValueError):
            resolve_firmware_version(ROOT, "v2.6.1-dirty")
        sample = 'include($ENV{IDF_PATH}/tools/cmake/project.cmake)\nset(PROJECT_VER "2.5.2")\nproject(xiaozhi)\n'
        patched = patch_project_ver(sample, "2.6.0")
        self.assertIn('set(PROJECT_VER "2.6.0")', patched)

    def test_inspect_firmware_binary_validates_magic_size_and_semver(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok_bin = Path(tmp) / "ok.bin"
            ok_bin.write_bytes(_make_fake_esp_app("2.6.0"))
            meta = inspect_firmware_binary(ok_bin)
            self.assertEqual(meta["version"], "2.6.0")
            self.assertEqual(meta["project"], "xiaozhi")
            self.assertEqual(meta["size"], 300 * 1024)

            bad_magic = Path(tmp) / "bad_magic.bin"
            bad_magic.write_bytes(_make_fake_esp_app("2.6.0", magic=0x00))
            with self.assertRaisesRegex(ValueError, "magic"):
                inspect_firmware_binary(bad_magic)

            too_big = Path(tmp) / "big.bin"
            too_big.write_bytes(_make_fake_esp_app("2.6.0", size=MAX_APP_BYTES + 16))
            with self.assertRaisesRegex(ValueError, "size"):
                inspect_firmware_binary(too_big)

    def test_overlay_ota_handler_resolves_lan_and_wan_host_and_mtime_cache(self):
        fixture = (
            "import os, time\n"
            "def get_vision_url(cfg):\n"
            "    return 'http://172.28.0.20:8003/mcp/vision/explain'\n"
            "class OTAHandler:\n"
            "    def __init__(self, bin_dir):\n"
            "        self.bin_dir = bin_dir\n"
            "        self.config = {}\n"
            "        self._bin_cache = {'updated_at': 0, 'ttl': 30, 'files_by_model': {}}\n"
            "    def _refresh_bin_cache_if_needed(self):\n"
            "        now = int(time.time())\n"
            "        ttl = int(self._bin_cache.get(\"ttl\", 30))\n"
            "        if now - int(\n"
            "            self._bin_cache.get(\"updated_at\", 0)\n"
            "        ) < ttl and self._bin_cache.get(\"files_by_model\"):\n"
            "            return\n"
            "        files_by_model = {'esp32-s3-epaper-3.97': [('2.6.0', 'esp32-s3-epaper-3.97_2.6.0.bin')]}\n"
            "        if True:\n"
            "            self._bin_cache[\"files_by_model\"] = files_by_model\n"
            "            self._bin_cache[\"updated_at\"] = now\n"
            "    def build_url(self, request, fname):\n"
            "        if True:\n"
            "            if True:\n"
            "                if True:\n"
            "                    if True:\n"
            "                        # Use get_vision_url to get the base URL and replace the path\n"
            "                        vision_url = get_vision_url(self.config)\n"
            "                        # Replace the path from \"/mcp/vision/explain\" to \"/xiaozhi/ota/download/{fname}\"\n"
            "                        chosen_url = vision_url.replace(\n"
            "                            \"/mcp/vision/explain\", f\"/xiaozhi/ota/download/{fname}\"\n"
            "                        )\n"
            "                        return chosen_url\n"
        )
        patched = overlay_ota_handler(fixture)
        ns = {}
        exec(patched, ns)
        with tempfile.TemporaryDirectory() as tmp:
            h = ns["OTAHandler"](tmp)
            h._refresh_bin_cache_if_needed()
            self.assertIn("dir_mtime", h._bin_cache)

            class Req:
                def __init__(self, headers, scheme="http"):
                    self.headers = headers
                    self.scheme = scheme

            lan_url = h.build_url(
                Req({"Host": "192.168.1.110:8780", "X-Forwarded-Proto": "http"}),
                "esp32-s3-epaper-3.97_2.6.0.bin",
            )
            self.assertEqual(
                lan_url,
                "http://192.168.1.110:8780/xiaozhi/ota/download/esp32-s3-epaper-3.97_2.6.0.bin",
            )
            wan_url = h.build_url(
                Req({"Host": "pet.birdshao.cn:8443", "X-Forwarded-Proto": "https"}),
                "esp32-s3-epaper-3.97_2.6.0.bin",
            )
            self.assertEqual(
                wan_url,
                "https://pet.birdshao.cn:8443/xiaozhi/ota/download/esp32-s3-epaper-3.97_2.6.0.bin",
            )
        with self.assertRaisesRegex(ValueError, "already"):
            overlay_ota_handler(patched)

    def test_nginx_templates_stream_ota_downloads(self):
        for rel in ("deploy/nginx/gateway.conf.template", "deploy/nginx/ingress.conf.template"):
            conf = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("location ^~ /xiaozhi/ota/download/", conf)
            self.assertIn("proxy_buffering off;", conf)


if __name__ == "__main__":
    unittest.main()
