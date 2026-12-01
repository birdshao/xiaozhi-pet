#!/usr/bin/env python3
"""Standardized ESP32-S3 (COM) + Android (LG V50 ADB) hardware debugging rig CLI.

Codifies verified Windows/Android hardware debug primitives so future board trials
need zero ad-hoc PowerShell probing:
- `preflight`: Detached `adb start-server` (prevents daemon restarts across shells),
  `/sdcard` free-space check, and passive `dtr=False, rts=False` serial check.
- `camera-preset`: Deterministic LG V50 camera switching (`epd-wide-60fps`,
  `v10-normal-30fps`, `restore-default`) via `uiautomator` XML inspection.
- `mp4-orient`: Lossless 36-byte MP4 `tkhd` rotation matrix inspector & patcher.
- `extract-audio`: Windows Media Foundation PCM16 WAV extraction (or `ffmpeg`
  on POSIX) + windowed RMS/peak dBFS analysis.
- `record-trial`: Synchronized phone video start -> `0x7FF000` sector flash ->
  `dtr=False` timestamped serial capture -> video stop -> `adb pull`.
"""
from __future__ import annotations

import argparse
import array
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave
import xml.etree.ElementTree as ET

APP_DEFAULT_PORT = "COM10"
DEFAULT_ADB_SERIAL = "LMV500N49d21dfb"

ROTATIONS: dict[str, tuple[int, ...]] = {
    "rot0": (0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000),
    "rot90": (0, 0x00010000, 0, -0x00010000, 0, 0, 0, 0, 0x40000000),
    "rot180": (-0x00010000, 0, 0, 0, -0x00010000, 0, 0, 0, 0x40000000),
    "rot270": (0, -0x00010000, 0, 0x00010000, 0, 0, 0, 0, 0x40000000),
}

MF_AUDIO_EXTRACTOR_PS1 = r'''param(
    [Parameter(Mandatory=$true)][string]$InputMp4,
    [Parameter(Mandatory=$true)][string]$OutputWav
)
$ErrorActionPreference = "Stop"
$code = @"
using System;
using System.IO;
using System.Runtime.InteropServices;

public static class MfAudioExtractorV2 {
    private static readonly Guid MF_MT_MAJOR_TYPE = new Guid("48eba18e-f8c9-4687-bf11-0a74c9f96a8f");
    private static readonly Guid MF_MT_SUBTYPE = new Guid("f7e34c9a-42e8-4714-b74b-cb29d72c35e5");
    private static readonly Guid MFMediaType_Audio = new Guid("73647561-0000-0010-8000-00aa00389b71");
    private static readonly Guid MFAudioFormat_PCM = new Guid("00000001-0000-0010-8000-00aa00389b71");
    private static readonly Guid MF_MT_AUDIO_NUM_CHANNELS = new Guid("37e48bf5-645e-4c5b-89de-ada9e29b696a");
    private static readonly Guid MF_MT_AUDIO_SAMPLES_PER_SECOND = new Guid("5faeeae7-0290-4c31-9e8a-c534f68d9dba");
    private static readonly Guid MF_MT_AUDIO_BITS_PER_SAMPLE = new Guid("f2deb57f-40fa-4764-aa33-ed4f2d1ff669");
    private const uint MF_SOURCE_READER_FIRST_AUDIO_STREAM = 0xFFFFFFFD;
    private const uint MF_SOURCE_READERF_ENDOFSTREAM = 0x00000002;

    [DllImport("mfplat.dll", ExactSpelling = true)]
    private static extern int MFStartup(uint version, uint flags);
    [DllImport("mfplat.dll", ExactSpelling = true)]
    private static extern int MFShutdown();
    [DllImport("mfplat.dll", ExactSpelling = true)]
    private static extern int MFCreateMediaType([MarshalAs(UnmanagedType.Interface)] out IMFAttributes ppMFType);
    [DllImport("mfreadwrite.dll", ExactSpelling = true, CharSet = CharSet.Unicode)]
    private static extern int MFCreateSourceReaderFromURL(string url, IntPtr attributes, [MarshalAs(UnmanagedType.Interface)] out IMFSourceReader reader);

    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("2cd2d921-c447-44a7-a13c-4adabfc247e3")]
    private interface IMFAttributes {
        [PreserveSig] int GetItem(ref Guid k, IntPtr v);
        [PreserveSig] int GetItemType(ref Guid k, out int t);
        [PreserveSig] int CompareItem(ref Guid k, IntPtr v, [MarshalAs(UnmanagedType.Bool)] out bool r);
        [PreserveSig] int Compare(IMFAttributes o, int t, [MarshalAs(UnmanagedType.Bool)] out bool r);
        [PreserveSig] int GetUINT32(ref Guid k, out uint v);
        [PreserveSig] int GetUINT64(ref Guid k, out ulong v);
        [PreserveSig] int GetDouble(ref Guid k, out double v);
        [PreserveSig] int GetGUID(ref Guid k, out Guid v);
        [PreserveSig] int GetStringLength(ref Guid k, out uint l);
        [PreserveSig] int GetString(ref Guid k, IntPtr s, uint c, out uint l);
        [PreserveSig] int GetAllocatedString(ref Guid k, out IntPtr s, out uint l);
        [PreserveSig] int GetBlobSize(ref Guid k, out uint l);
        [PreserveSig] int GetBlob(ref Guid k, IntPtr b, uint c, out uint l);
        [PreserveSig] int GetAllocatedBlob(ref Guid k, out IntPtr b, out uint l);
        [PreserveSig] int GetUnknown(ref Guid k, ref Guid riid, out IntPtr p);
        [PreserveSig] int SetItem(ref Guid k, IntPtr v);
        [PreserveSig] int DeleteItem(ref Guid k);
        [PreserveSig] int DeleteAllItems();
        [PreserveSig] int SetUINT32(ref Guid k, uint v);
        [PreserveSig] int SetUINT64(ref Guid k, ulong v);
        [PreserveSig] int SetDouble(ref Guid k, double v);
        [PreserveSig] int SetGUID(ref Guid k, ref Guid v);
        [PreserveSig] int SetString(ref Guid k, [MarshalAs(UnmanagedType.LPWStr)] string v);
        [PreserveSig] int SetBlob(ref Guid k, IntPtr b, uint c);
        [PreserveSig] int SetUnknown(ref Guid k, [MarshalAs(UnmanagedType.IUnknown)] object v);
        [PreserveSig] int LockStore();
        [PreserveSig] int UnlockStore();
        [PreserveSig] int GetCount(out uint c);
        [PreserveSig] int GetItemByIndex(uint i, out Guid k, IntPtr v);
        [PreserveSig] int CopyAllItems(IMFAttributes d);
    }

    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("045FA593-8799-42b8-BC8D-8968C6453507")]
    private interface IMFMediaBuffer {
        [PreserveSig] int Lock(out IntPtr ppbBuffer, out uint pcbMaxLength, out uint pcbCurrentLength);
        [PreserveSig] int Unlock();
        [PreserveSig] int GetCurrentLength(out uint pcbCurrentLength);
        [PreserveSig] int SetCurrentLength(uint cbCurrentLength);
        [PreserveSig] int GetMaxLength(out uint pcbMaxLength);
    }

    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("c40a00f2-b93a-4d80-ae8c-5a1c634f58e4")]
    private interface IMFSample {
        [PreserveSig] int A01(); [PreserveSig] int A02(); [PreserveSig] int A03(); [PreserveSig] int A04(); [PreserveSig] int A05();
        [PreserveSig] int A06(); [PreserveSig] int A07(); [PreserveSig] int A08(); [PreserveSig] int A09(); [PreserveSig] int A10();
        [PreserveSig] int A11(); [PreserveSig] int A12(); [PreserveSig] int A13(); [PreserveSig] int A14(); [PreserveSig] int A15();
        [PreserveSig] int A16(); [PreserveSig] int A17(); [PreserveSig] int A18(); [PreserveSig] int A19(); [PreserveSig] int A20();
        [PreserveSig] int A21(); [PreserveSig] int A22(); [PreserveSig] int A23(); [PreserveSig] int A24(); [PreserveSig] int A25();
        [PreserveSig] int A26(); [PreserveSig] int A27(); [PreserveSig] int A28(); [PreserveSig] int A29(); [PreserveSig] int A30();
        [PreserveSig] int GetSampleFlags(out uint f);
        [PreserveSig] int SetSampleFlags(uint f);
        [PreserveSig] int GetSampleTime(out long t);
        [PreserveSig] int SetSampleTime(long t);
        [PreserveSig] int GetSampleDuration(out long d);
        [PreserveSig] int SetSampleDuration(long d);
        [PreserveSig] int GetBufferCount(out uint c);
        [PreserveSig] int GetBufferByIndex(uint i, [MarshalAs(UnmanagedType.Interface)] out IMFMediaBuffer b);
        [PreserveSig] int ConvertToContiguousBuffer([MarshalAs(UnmanagedType.Interface)] out IMFMediaBuffer b);
    }

    [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("70ae66f2-c809-4e4f-8915-bdcb406b7993")]
    private interface IMFSourceReader {
        [PreserveSig] int GetStreamSelection(uint idx, [MarshalAs(UnmanagedType.Bool)] out bool sel);
        [PreserveSig] int SetStreamSelection(uint idx, [MarshalAs(UnmanagedType.Bool)] bool sel);
        [PreserveSig] int GetNativeMediaType(uint idx, uint mtIdx, [MarshalAs(UnmanagedType.Interface)] out IMFAttributes mt);
        [PreserveSig] int GetCurrentMediaType(uint idx, [MarshalAs(UnmanagedType.Interface)] out IMFAttributes mt);
        [PreserveSig] int SetCurrentMediaType(uint idx, IntPtr res, [MarshalAs(UnmanagedType.Interface)] IMFAttributes mt);
        [PreserveSig] int SetCurrentPosition(ref Guid fmt, IntPtr pos);
        [PreserveSig] int ReadSample(uint idx, uint flags, out uint actualIdx, out uint streamFlags, out long ts, [MarshalAs(UnmanagedType.Interface)] out IMFSample sample);
    }

    public static string ExtractToWav(string mp4Path, string wavPath) {
        int hr = MFStartup(0x00020070, 0);
        if (hr < 0) Marshal.ThrowExceptionForHR(hr);
        try {
            IMFSourceReader reader;
            hr = MFCreateSourceReaderFromURL(mp4Path, IntPtr.Zero, out reader);
            if (hr < 0) Marshal.ThrowExceptionForHR(hr);
            IMFAttributes req;
            hr = MFCreateMediaType(out req);
            if (hr < 0) Marshal.ThrowExceptionForHR(hr);
            Guid kMaj = MF_MT_MAJOR_TYPE, vMaj = MFMediaType_Audio;
            Guid kSub = MF_MT_SUBTYPE, vSub = MFAudioFormat_PCM;
            Guid kCh = MF_MT_AUDIO_NUM_CHANNELS, kRate = MF_MT_AUDIO_SAMPLES_PER_SECOND, kBits = MF_MT_AUDIO_BITS_PER_SAMPLE;
            Marshal.ThrowExceptionForHR(req.SetGUID(ref kMaj, ref vMaj));
            Marshal.ThrowExceptionForHR(req.SetGUID(ref kSub, ref vSub));
            Marshal.ThrowExceptionForHR(req.SetUINT32(ref kBits, 16));
            Marshal.ThrowExceptionForHR(reader.SetCurrentMediaType(MF_SOURCE_READER_FIRST_AUDIO_STREAM, IntPtr.Zero, req));
            IMFAttributes actual;
            Marshal.ThrowExceptionForHR(reader.GetCurrentMediaType(MF_SOURCE_READER_FIRST_AUDIO_STREAM, out actual));
            uint ch = 2, rate = 48000, bits = 16;
            actual.GetUINT32(ref kCh, out ch);
            actual.GetUINT32(ref kRate, out rate);
            actual.GetUINT32(ref kBits, out bits);
            using (var pcm = new MemoryStream()) {
                while (true) {
                    uint aIdx, sFlags; long ts; IMFSample sample;
                    hr = reader.ReadSample(MF_SOURCE_READER_FIRST_AUDIO_STREAM, 0, out aIdx, out sFlags, out ts, out sample);
                    if (hr < 0) Marshal.ThrowExceptionForHR(hr);
                    if ((sFlags & MF_SOURCE_READERF_ENDOFSTREAM) != 0) break;
                    if (sample != null) {
                        IMFMediaBuffer buf;
                        Marshal.ThrowExceptionForHR(sample.ConvertToContiguousBuffer(out buf));
                        IntPtr ptr; uint maxLen, curLen;
                        Marshal.ThrowExceptionForHR(buf.Lock(out ptr, out maxLen, out curLen));
                        byte[] chunk = new byte[curLen];
                        Marshal.Copy(ptr, chunk, 0, (int)curLen);
                        pcm.Write(chunk, 0, (int)curLen);
                        buf.Unlock();
                        Marshal.ReleaseComObject(buf);
                        Marshal.ReleaseComObject(sample);
                    }
                }
                byte[] data = pcm.ToArray();
                using (var fs = File.Create(wavPath))
                using (var bw = new BinaryWriter(fs)) {
                    int byteRate = (int)(rate * ch * (bits / 8));
                    short blockAlign = (short)(ch * (bits / 8));
                    bw.Write(System.Text.Encoding.ASCII.GetBytes("RIFF"));
                    bw.Write(36 + data.Length);
                    bw.Write(System.Text.Encoding.ASCII.GetBytes("WAVEfmt "));
                    bw.Write(16);
                    bw.Write((short)1);
                    bw.Write((short)ch);
                    bw.Write((int)rate);
                    bw.Write(byteRate);
                    bw.Write(blockAlign);
                    bw.Write((short)bits);
                    bw.Write(System.Text.Encoding.ASCII.GetBytes("data"));
                    bw.Write(data.Length);
                    bw.Write(data);
                }
                return string.Format("ch={0} rate={1} bits={2} pcm_bytes={3}", ch, rate, bits, data.Length);
            }
        } finally {
            MFShutdown();
        }
    }
}
"@
Add-Type -TypeDefinition $code
[MfAudioExtractorV2]::ExtractToWav($InputMp4, $OutputWav)
'''


def parse_bounds_center(bounds: str) -> tuple[int, int] | None:
    m = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", bounds.strip())
    if not m:
        return None
    x0, y0, x1, y1 = (int(v) for v in m.groups())
    return ((x0 + x1) // 2, (y0 + y1) // 2)


def parse_lg_camera_ui(xml_text: str) -> dict:
    """Parse an LG V50 uiautomator dump into structured camera controls."""
    root = ET.fromstring(xml_text)
    info: dict = {
        "shutter_desc": None,
        "shutter_center": None,
        "settings_center": None,
        "video_selected": False,
        "photo_selected": False,
        "lens": None,
        "lens_center": None,
        "hdr_checked": None,
        "hdr_center": None,
        "steady_checked": None,
        "steady_center": None,
        "video_size_center": None,
        "resolutions": {},
    }
    pending_switch_for: str | None = None
    for node in root.iter("node"):
        rid = node.attrib.get("resource-id", "")
        txt = node.attrib.get("text", "")
        desc = node.attrib.get("content-desc", "")
        bounds = node.attrib.get("bounds", "")
        center = parse_bounds_center(bounds)
        if rid == "com.lge.camera:id/shutter_large_comp":
            info["shutter_desc"] = desc
            info["shutter_center"] = center
        elif rid == "com.lge.camera:id/quick_button_setting_expand":
            info["settings_center"] = center
        elif rid == "com.lge.camera:id/usp_title_view" and node.attrib.get("selected") == "true":
            if desc == "视频":
                info["video_selected"] = True
            elif desc == "照片":
                info["photo_selected"] = True
        elif rid == "com.lge.camera:id/btn_dualview_wide_range":
            info["lens"] = "wide"
            info["lens_center"] = center
        elif rid == "com.lge.camera:id/btn_dualview_normal_range":
            info["lens"] = "normal"
            info["lens_center"] = center
        elif rid == "com.lge.camera:id/settings_title_textview":
            if txt == "HDR":
                pending_switch_for = "hdr"
            elif txt == "稳定记录":
                pending_switch_for = "steady"
            else:
                pending_switch_for = None
        elif rid == "com.lge.camera:id/setting_switch" and pending_switch_for:
            checked = node.attrib.get("checked") == "true"
            if pending_switch_for == "hdr":
                info["hdr_checked"] = checked
                info["hdr_center"] = center
            elif pending_switch_for == "steady":
                info["steady_checked"] = checked
                info["steady_center"] = center
            pending_switch_for = None
        elif rid == "com.lge.camera:id/quick_setting_video_size":
            info["video_size_center"] = center
        elif rid == "android:id/text1" and txt and center:
            info["resolutions"][txt] = {
                "center": center,
                "checked": node.attrib.get("checked") == "true",
            }
    return info


def find_mp4_tkhd_matrix_offset(mp4_path: Path) -> tuple[int, bytes, tuple[int, int]]:
    """Locate the video track tkhd 36-byte transformation matrix offset in an MP4."""
    size_total = mp4_path.stat().st_size
    chunks: list[tuple[int, bytes]] = []
    with mp4_path.open("rb") as f:
        head = f.read(min(size_total, 4 * 1024 * 1024))
        chunks.append((0, head))
        if size_total > 4 * 1024 * 1024:
            tail_len = min(size_total, 8 * 1024 * 1024)
            tail_off = size_total - tail_len
            f.seek(tail_off)
            chunks.append((tail_off, f.read(tail_len)))

    candidates = []
    for base_off, buf in chunks:
        pos = 0
        while True:
            idx = buf.find(b"tkhd", pos)
            if idx < 0:
                break
            pos = idx + 4
            if idx < 4 or idx + 88 > len(buf):
                continue
            (atom_size,) = struct.unpack_from(">I", buf, idx - 4)
            version = buf[idx + 4]
            if atom_size not in (92, 104) or version not in (0, 1):
                continue
            mat_rel = idx + 4 + (40 if version == 0 else 52)
            if mat_rel + 44 > len(buf):
                continue
            mat_bytes = buf[mat_rel : mat_rel + 36]
            mat_vals = struct.unpack(">9i", mat_bytes)
            w_fixed, h_fixed = struct.unpack_from(">II", buf, mat_rel + 36)
            w_px, h_px = w_fixed >> 16, h_fixed >> 16
            if mat_vals[8] == 0x40000000 and w_px > 0 and h_px > 0:
                abs_off = base_off + mat_rel
                if not any(c[0] == abs_off for c in candidates):
                    candidates.append((abs_off, mat_bytes, (w_px, h_px)))
    if not candidates:
        raise RuntimeError(f"Could not locate video tkhd matrix in {mp4_path}")
    candidates.sort(key=lambda c: c[2][0] * c[2][1], reverse=True)
    return candidates[0]


def patch_mp4_tkhd_matrix(mp4_path: Path, rot_name: str) -> dict:
    if rot_name not in ROTATIONS:
        raise ValueError(f"Unknown rotation {rot_name!r}; expected one of {sorted(ROTATIONS)}")
    off, orig_bytes, dims = find_mp4_tkhd_matrix_offset(mp4_path)
    new_bytes = struct.pack(">9i", *ROTATIONS[rot_name])
    with mp4_path.open("r+b") as f:
        f.seek(off)
        if f.read(36) != orig_bytes:
            raise RuntimeError("MP4 tkhd matrix bytes changed unexpectedly")
        f.seek(off)
        f.write(new_bytes)
    return {
        "mp4": str(mp4_path),
        "matrix_offset": off,
        "track_dims": list(dims),
        "orig_hex": orig_bytes.hex(),
        "new_rot": rot_name,
        "new_hex": new_bytes.hex(),
    }


def analyze_wav_dbfs(wav_path: Path, windows: list[tuple[str, float, float]] | None = None) -> dict:
    """Compute overall, per-second, and named-window RMS & peak dBFS on a PCM16 WAV."""
    with wave.open(str(wav_path), "rb") as wf:
        ch = wf.getnchannels()
        width = wf.getsampwidth()
        sr = wf.getframerate()
        nframes = wf.getnframes()
        if width != 2:
            raise ValueError(f"Expected 16-bit PCM WAV, got {width * 8}-bit")
        raw = wf.readframes(nframes)
    samples = array.array("h")
    samples.frombytes(raw)
    if sys.byteorder != "little":
        samples.byteswap()

    def _window_stats(t0: float, t1: float) -> dict:
        f0 = max(0, int(t0 * sr))
        f1 = min(nframes, int(t1 * sr))
        if f1 <= f0:
            return {"rms_dbfs": -120.0, "peak_dbfs": -120.0}
        s0, s1 = f0 * ch, f1 * ch
        seg = samples[s0:s1]
        sum_sq = 0.0
        peak = 0
        for v in seg:
            av = -v if v < 0 else v
            if av > peak:
                peak = av
            sum_sq += v * v
        rms = math.sqrt(sum_sq / len(seg)) / 32768.0 if seg else 0.0
        pk = peak / 32768.0
        return {
            "rms_dbfs": round(20.0 * math.log10(max(rms, 1e-6)), 2),
            "peak_dbfs": round(20.0 * math.log10(max(pk, 1e-6)), 2),
        }

    dur = nframes / sr if sr > 0 else 0.0
    named = {}
    for label, t0, t1 in windows or ():
        named[label] = _window_stats(t0, t1)
    return {
        "path": str(wav_path),
        "channels": ch,
        "sample_rate": sr,
        "duration_s": round(dur, 3),
        "overall": _window_stats(0.0, dur),
        "windows": named,
    }


def ensure_adb_server_detached() -> None:
    """Start adb server detached from current shell pipes so it stays alive on Windows."""
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        )
    subprocess.run(["adb", "start-server"], check=False, **kwargs)


def extract_mp4_audio_to_wav(mp4_path: Path, wav_path: Path) -> str:
    mp4_path = mp4_path.resolve()
    wav_path = wav_path.resolve()
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        with tempfile.TemporaryDirectory(prefix="hw_rig_mf_") as tmp:
            ps1 = Path(tmp) / "extract.ps1"
            ps1.write_text(MF_AUDIO_EXTRACTOR_PS1, encoding="utf-8")
            res = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(ps1),
                    "-InputMp4",
                    str(mp4_path),
                    "-OutputWav",
                    str(wav_path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=True,
            )
            return res.stdout.strip()
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found on PATH for non-Windows audio extraction")
    subprocess.run(
        [ffmpeg, "-y", "-i", str(mp4_path), "-vn", "-acodec", "pcm_s16le", str(wav_path)],
        check=True,
        capture_output=True,
    )
    return "ffmpeg_ok"


def _adb_cmd(serial_id: str, *args: str) -> str:
    res = subprocess.run(
        ["adb", "-s", serial_id, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    return res.stdout


def _dump_camera_ui(serial_id: str) -> dict:
    _adb_cmd(serial_id, "shell", "uiautomator", "dump", "/sdcard/ui.xml")
    with tempfile.TemporaryDirectory(prefix="lg_ui_") as tmp:
        local = Path(tmp) / "ui.xml"
        subprocess.run(["adb", "-s", serial_id, "pull", "/sdcard/ui.xml", str(local)],
                       check=True, capture_output=True)
        return parse_lg_camera_ui(local.read_text(encoding="utf-8", errors="replace"))


def _tap(serial_id: str, pt: tuple[int, int], wait_s: float = 0.6) -> None:
    _adb_cmd(serial_id, "shell", "input", "tap", str(pt[0]), str(pt[1]))
    time.sleep(wait_s)


def apply_lg_camera_preset(serial_id: str, preset: str) -> dict:
    ensure_adb_server_detached()
    _adb_cmd(serial_id, "shell", "input", "keyevent", "KEYCODE_WAKEUP")
    time.sleep(0.3)
    _adb_cmd(serial_id, "shell", "am", "force-stop", "com.lge.camera")
    time.sleep(0.4)
    _adb_cmd(serial_id, "shell", "am", "start", "-a", "android.media.action.STILL_IMAGE_CAMERA")
    time.sleep(1.8)
    # Switch to Video to adjust HDR / Steady / Video Resolution reliably
    _adb_cmd(serial_id, "shell", "input", "swipe", "1100", "1500", "340", "1500", "220")
    time.sleep(1.2)
    ui = _dump_camera_ui(serial_id)

    want_hdr = preset == "restore-default"
    want_steady = preset == "restore-default"
    want_res = "FHD 16:9 (60fps) 1920x1080" if preset == "epd-wide-60fps" else "FHD 16:9 1920x1080"
    want_lens = "wide" if preset == "epd-wide-60fps" else "normal"

    if ui["settings_center"]:
        _tap(serial_id, ui["settings_center"], 0.8)
        s_ui = _dump_camera_ui(serial_id)
        if s_ui["hdr_checked"] is not None and s_ui["hdr_checked"] != want_hdr and s_ui["hdr_center"]:
            _tap(serial_id, (1300, s_ui["hdr_center"][1]), 0.5)
        if s_ui["steady_checked"] is not None and s_ui["steady_checked"] != want_steady and s_ui["steady_center"]:
            _tap(serial_id, (1300, s_ui["steady_center"][1]), 0.5)
        if s_ui["video_size_center"]:
            _tap(serial_id, s_ui["video_size_center"], 0.7)
            r_ui = _dump_camera_ui(serial_id)
            if want_res in r_ui["resolutions"]:
                _tap(serial_id, r_ui["resolutions"][want_res]["center"], 0.6)
        _tap(serial_id, ui["settings_center"], 0.8)

    ui = _dump_camera_ui(serial_id)
    if ui["lens"] and ui["lens"] != want_lens and ui["lens_center"]:
        _tap(serial_id, ui["lens_center"], 0.8)
        ui = _dump_camera_ui(serial_id)

    if preset == "restore-default":
        _adb_cmd(serial_id, "shell", "input", "swipe", "340", "1500", "1100", "1500", "220")
        time.sleep(1.0)
        ui = _dump_camera_ui(serial_id)
        _adb_cmd(serial_id, "shell", "input", "keyevent", "KEYCODE_HOME")

    return {"preset": preset, "final_ui": ui}


def run_preflight(port: str, serial_id: str, passive_s: float) -> dict:
    ensure_adb_server_detached()
    devices = _adb_cmd(serial_id, "get-state").strip()
    df_out = _adb_cmd(serial_id, "shell", "df", "-h", "/sdcard").strip()
    lines: list[str] = []
    if passive_s > 0:
        import serial  # type: ignore[import-not-found]

        ser = serial.Serial()
        ser.port = port
        ser.baudrate = 115200
        ser.timeout = 0.25
        ser.dtr = False
        ser.rts = False
        ser.open()
        try:
            end = time.time() + passive_s
            while time.time() < end:
                raw = ser.readline()
                if raw:
                    lines.append(raw.decode("utf-8", errors="replace").rstrip("\r\n"))
        finally:
            ser.close()
    return {
        "adb_serial": serial_id,
        "adb_state": devices,
        "sdcard_df": df_out,
        "port": port,
        "passive_lines": len(lines),
        "sample_lines": lines[:8],
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pre = sub.add_parser("preflight", help="Check detached ADB server, /sdcard space, and passive COM serial")
    p_pre.add_argument("--port", default=APP_DEFAULT_PORT)
    p_pre.add_argument("--adb-serial", default=DEFAULT_ADB_SERIAL)
    p_pre.add_argument("--passive-s", type=float, default=2.0)

    p_cam = sub.add_parser("camera-preset", help="Apply an LG V50 camera preset deterministically")
    p_cam.add_argument("--adb-serial", default=DEFAULT_ADB_SERIAL)
    p_cam.add_argument("--preset", choices=("epd-wide-60fps", "v10-normal-30fps", "restore-default"), required=True)

    p_ori = sub.add_parser("mp4-orient", help="Inspect or patch MP4 tkhd 36-byte rotation matrix")
    p_ori.add_argument("--mp4", required=True, type=Path)
    p_ori.add_argument("--apply-rot", choices=sorted(ROTATIONS))

    p_aud = sub.add_parser("extract-audio", help="Extract PCM16 WAV from MP4 and report dBFS levels")
    p_aud.add_argument("--mp4", required=True, type=Path)
    p_aud.add_argument("--wav", required=True, type=Path)

    args = parser.parse_args(argv)
    if args.cmd == "preflight":
        print(json.dumps(run_preflight(args.port, args.adb_serial, args.passive_s), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "camera-preset":
        print(json.dumps(apply_lg_camera_preset(args.adb_serial, args.preset), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "mp4-orient":
        if args.apply_rot:
            res = patch_mp4_tkhd_matrix(args.mp4, args.apply_rot)
        else:
            off, raw, dims = find_mp4_tkhd_matrix_offset(args.mp4)
            vals = struct.unpack(">9i", raw)
            name = next((k for k, v in ROTATIONS.items() if v == vals), "custom")
            res = {"mp4": str(args.mp4), "matrix_offset": off, "track_dims": list(dims), "rotation": name}
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "extract-audio":
        msg = extract_mp4_audio_to_wav(args.mp4, args.wav)
        stats = analyze_wav_dbfs(args.wav)
        print(json.dumps({"extractor": msg, **stats}, ensure_ascii=False, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
