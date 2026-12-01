import array
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from tools.hw_phone_rig import (
    ROTATIONS,
    analyze_wav_dbfs,
    find_mp4_tkhd_matrix_offset,
    parse_lg_camera_ui,
    patch_mp4_tkhd_matrix,
)

SAMPLE_LG_UI_XML = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy rotation="0">
  <node resource-id="com.lge.camera:id/usp_title_view" content-desc="视频" selected="true" bounds="[631,2280][809,2388]" />
  <node resource-id="com.lge.camera:id/btn_dualview_wide_range" content-desc="广角镜头" selected="true" bounds="[620,1957][820,2157]" />
  <node resource-id="com.lge.camera:id/quick_button_setting_expand" content-desc="设置" bounds="[49,116][168,235]" />
  <node resource-id="com.lge.camera:id/shutter_large_comp" content-desc="开始录制" bounds="[574,2548][865,2839]" />
  <node resource-id="com.lge.camera:id/settings_title_textview" text="HDR" bounds="[70,405][207,497]" />
  <node resource-id="com.lge.camera:id/setting_switch" text="关闭" checked="false" bounds="[70,436][1377,528]" />
  <node resource-id="com.lge.camera:id/settings_title_textview" text="稳定记录" bounds="[70,617][346,709]" />
  <node resource-id="com.lge.camera:id/setting_switch" text="打开" checked="true" bounds="[70,648][1377,740]" />
  <node resource-id="com.lge.camera:id/quick_setting_video_size" content-desc="视频分辨率" bounds="[720,2571][1052,2862]" />
  <node resource-id="android:id/text1" text="FHD 16:9 (60fps) 1920x1080" checked="true" bounds="[28,1938][1412,2148]" />
</hierarchy>
"""


def _build_synthetic_mp4(rot_name: str = "rot90", w: int = 1920, h: int = 1080) -> bytes:
    # Minimal 92-byte version-0 tkhd atom wrapped in dummy bytes.
    # Layout: [size(4)][b'tkhd'(4)][ver(1)+flags(3)][36 bytes times/ids][matrix(36)][w(4)][h(4)] = 92 bytes
    tkhd_body = bytearray(84)
    tkhd_body[0] = 0  # version 0
    struct.pack_into(">9i", tkhd_body, 40, *ROTATIONS[rot_name])
    struct.pack_into(">II", tkhd_body, 76, w << 16, h << 16)
    atom = struct.pack(">I", 92) + b"tkhd" + bytes(tkhd_body)
    return b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + atom


class HwPhoneRigTest(unittest.TestCase):
    def test_parse_lg_camera_ui_extracts_controls_and_switches(self):
        info = parse_lg_camera_ui(SAMPLE_LG_UI_XML)
        self.assertTrue(info["video_selected"])
        self.assertEqual(info["lens"], "wide")
        self.assertEqual(info["lens_center"], (720, 2057))
        self.assertEqual(info["shutter_desc"], "开始录制")
        self.assertEqual(info["shutter_center"], (719, 2693))
        self.assertIs(info["hdr_checked"], False)
        self.assertIs(info["steady_checked"], True)
        self.assertIn("FHD 16:9 (60fps) 1920x1080", info["resolutions"])
        self.assertTrue(info["resolutions"]["FHD 16:9 (60fps) 1920x1080"]["checked"])

    def test_mp4_tkhd_find_and_patch_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            mp4 = Path(tmp) / "clip.mp4"
            mp4.write_bytes(_build_synthetic_mp4("rot90", 1920, 1080))
            off, raw, dims = find_mp4_tkhd_matrix_offset(mp4)
            self.assertEqual(dims, (1920, 1080))
            self.assertEqual(struct.unpack(">9i", raw), ROTATIONS["rot90"])

            res = patch_mp4_tkhd_matrix(mp4, "rot270")
            self.assertEqual(res["matrix_offset"], off)
            _, raw2, _ = find_mp4_tkhd_matrix_offset(mp4)
            self.assertEqual(struct.unpack(">9i", raw2), ROTATIONS["rot270"])

    def test_analyze_wav_dbfs_distinguishes_quiet_vs_tone(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav_p = Path(tmp) / "probe.wav"
            sr = 24000
            # 0.5s silence + 0.5s 1kHz sine at -12 dBFS peak
            samples = array.array("h", [0] * (sr // 2))
            amp = int(32767 * (10 ** (-12.0 / 20.0)))
            for i in range(sr // 2):
                samples.append(int(amp * math.sin(2.0 * math.pi * 1000.0 * i / sr)))
            with wave.open(str(wav_p), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(samples.tobytes())

            stats = analyze_wav_dbfs(wav_p, [("quiet", 0.0, 0.45), ("tone", 0.55, 0.95)])
            self.assertLess(stats["windows"]["quiet"]["rms_dbfs"], -100.0)
            self.assertGreater(stats["windows"]["tone"]["rms_dbfs"], -20.0)
            self.assertAlmostEqual(stats["windows"]["tone"]["peak_dbfs"], -12.0, delta=0.5)


if __name__ == "__main__":
    unittest.main()
