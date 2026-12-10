#!/usr/bin/env python3
"""Build and verify the TuanTuan V9-V10 interactive single-page preview portal.

Reads the generated manifests under `<preview-root>` (default
`C:\\Users\\bird\\dev\\xiaozhi-pet-preview`):
  - `firmware_assets/manifest.json`
  - `media_assets/courses_manifest.json`
  - `media_assets/books_manifest.json`
  - `media_assets/voices_manifest.json`

Outputs:
  - `<preview-root>/portal_data.json`
  - `<preview-root>/index.html` (with embedded `<script id="portal-data">` so
    both `file://` double-click and local HTTP serving work out of the box)
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import tempfile
from typing import Any

from tools.v10_portal_template import render_portal_html

DEFAULT_PREVIEW_ROOT = Path(r"C:\Users\bird\dev\xiaozhi-pet-preview")

V10_NEW_COURSE_SLUGS = {
    "shapes_and_stars",
    "big_small_compare",
    "counting_1_to_5_plus",
    "animal_friends_habits",
    "block_tower_math",
    "daily_good_habits",
}

V10_NEW_BOOK_IDS = {1021, 1022, 1023, 1024, 1025, 1026, 905}
V10_NEW_BOOK_SLUGS = {
    "tuantuan_garden",
    "tuantuan_rain",
    "tuantuan_market",
    "tuantuan_doctor",
    "tuantuan_share",
    "tuantuan_moon",
    "interactive_test",
}

V10_BRAIN_GAME_KEYS = {
    "addsub",
    "add_sub",
    "countcompare",
    "count_compare",
    "oddoneout",
    "odd_one_out",
    "halfmatch",
    "half_match",
    "sequencenext",
    "sequence_next",
    "whereisit",
    "where_is_it",
    "emotionmatch",
    "emotion_match",
    "dailysafety",
    "daily_safety",
}

GAME_ALIASES: dict[str, tuple[int, tuple[str, ...]]] = {
    "memory4": (21, ("记忆翻牌", "翻牌", "memory4", "memory_4")),
    "memory6": (21, ("记忆翻牌（6", "6牌翻牌", "6张翻牌", "memory6", "memory_6")),
    "maze": (23, ("迷宫", "大迷宫", "maze")),
    "dice": (24, ("摇骰子", "骰子", "dice")),
    "tree": (25, ("摇果树", "果树", "tree")),
    "statue": (26, ("木头人", "statue")),
    "daynight": (27, ("天黑天亮", "昼夜", "白天黑夜", "daynight", "day_night")),
    "shapes": (28, ("找形状", "找一样", "shapes")),
    "counting": (29, ("数数", "数一数", "counting")),
    "spotdiff": (30, ("找不同", "spotdiff", "spot_diff")),
    "mamababy": (31, ("妈妈宝宝", "mamababy", "mama_baby")),
    "sizeorder": (32, ("大小排队", "sizeorder", "size_order")),
    "pattern": (33, ("找规律", "pattern")),
    "classify": (34, ("分类", "classify")),
    "shadow": (35, ("找影子", "shadow")),
    "leftright": (36, ("左右", "leftright", "left_right")),
    "clock": (37, ("认时钟", "时钟", "clock")),
    "weather": (38, ("天气穿衣", "天气", "weather")),
    "soundanimals": (40, ("声音猜猜看：小动物", "听音小动物", "动物声音", "soundanimals", "sound_animals")),
    "soundvehicles": (41, ("声音猜猜看：交通", "交通工具", "soundvehicles", "sound_vehicles")),
    "soundmusic": (42, ("声音猜猜看：小小乐器", "小小乐器", "soundmusic", "sound_music")),
    "soundhome": (43, ("声音猜猜看：生活", "生活声音", "soundhome", "sound_home")),
    "rhythmband": (44, ("节奏乐队", "跟拍节奏", "rhythmband", "rhythm_band", "rhythm")),
    "addsub": (60, ("加一加少一少", "加减", "addsub", "add_sub")),
    "countcompare": (61, ("比多少", "数量比较", "countcompare", "count_compare")),
    "oddoneout": (62, ("谁和大家不一样", "找异类", "oddoneout", "odd_one_out")),
    "halfmatch": (63, ("拼出另一半", "另一半", "对称拼图", "halfmatch", "half_match")),
    "sequencenext": (64, ("先做什么再做什么", "先后顺序", "事件顺序", "sequencenext", "sequence_next")),
    "whereisit": (65, ("空间方位小侦探", "空间方位", "上下里外", "whereisit", "where_is_it")),
    "emotionmatch": (66, ("懂情绪好朋友", "情绪识别", "表情情绪", "emotionmatch", "emotion_match")),
    "dailysafety": (67, ("安全好习惯小卫士", "日常安全", "安全常识", "dailysafety", "daily_safety")),
}

HINT_SLUG_MAP: dict[str, str] = {
    "dialselectpress": "first_dial_select",
    "dial_select_press": "first_dial_select",
    "dialpressholdback": "first_dial_hold_back",
    "dial_press_hold_back": "first_dial_hold_back",
    "boottalk": "first_boot_talk",
    "boot_talk": "first_boot_talk",
    "holddialrecord": "first_hold_record",
    "hold_dial_record": "first_hold_record",
    "presstostart": "first_press_start",
    "press_to_start": "first_press_start",
    "tiltboard": "first_tilt_board",
    "tilt_board": "first_tilt_board",
    "shakegentle": "first_shake_gentle",
    "shake_gentle": "first_shake_gentle",
    "flipfacedown": "first_flip_down",
    "flip_face_down": "first_flip_down",
    "flipfaceup": "first_flip_up",
    "flip_face_up": "first_flip_up",
    "micblow": "first_mic_blow",
    "mic_blow": "first_mic_blow",
    "micclap": "first_mic_clap",
    "mic_clap": "first_mic_clap",
}

ACTION_META_ZH: dict[str, tuple[str, str]] = {
    "shake": ("轻轻摇一摇", "轻轻晃动机身（睡前/关体感时也可转拨轮），触发画面变化与音效"),
    "face_down": ("翻转扣下再翻起", "把团团轻轻扣在桌面再翻回正面（或转拨轮），触发黑夜/惊喜变化"),
    "dial_turn": ("转转拨轮找一找", "上下拨动右侧三向拨轮，让藏起来的小伙伴探出头来"),
}

TEMPERAMENT_ZH_MAP = {
    "": "全部",
    "all": "全部",
    "any": "全部",
    "kany": "全部",
    "curious": "好奇型",
    "kcurious": "好奇型",
    "gentle": "温柔型",
    "kgentle": "温柔型",
    "lively": "活泼型",
    "klively": "活泼型",
}


class PortalBuildError(ValueError):
    """Raised when manifest normalization or asset verification fails."""


def _first_str(obj: dict[str, Any], keys: tuple[str, ...], default: str = "") -> str:
    for k in keys:
        val = obj.get(k)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, int) and k in ("id", "slug"):
            return str(val)
    return default


def _first_int(obj: dict[str, Any], keys: tuple[str, ...], default: int | None = None) -> int | None:
    for k in keys:
        val = obj.get(k)
        if isinstance(val, bool):
            continue
        if isinstance(val, int):
            return val
        if isinstance(val, str) and val.strip().isdigit():
            return int(val.strip())
    return default


def _load_json_if_exists(path: Path) -> Any:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def resolve_asset_relpath(
    raw_path: Any,
    *,
    preview_root: Path,
    manifest_dir: Path,
    item_dir: Path | None = None,
) -> str:
    """Normalize a manifest asset reference to a clean POSIX path relative to preview_root."""
    if not raw_path or not isinstance(raw_path, str):
        return ""
    cleaned = raw_path.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned:
        return ""
    if "://" in cleaned or cleaned.startswith("/") or re.match(r"^[A-Za-z]:", cleaned):
        raise PortalBuildError(f"Asset path must be relative, got: {raw_path!r}")
    posix = PurePosixPath(cleaned)
    if ".." in posix.parts:
        raise PortalBuildError(f"Parent traversal '..' forbidden in asset path: {raw_path!r}")

    preview_root_res = preview_root.resolve()
    candidates: list[Path] = []
    if item_dir is not None:
        candidates.append((item_dir / cleaned).resolve())
    candidates.append((manifest_dir / cleaned).resolve())
    candidates.append((preview_root_res / cleaned).resolve())

    chosen: Path | None = None
    for cand in candidates:
        if cand.is_file():
            chosen = cand
            break
    if chosen is None:
        # Fall back to manifest-relative location so strict check reports exact expected file.
        chosen = (manifest_dir / cleaned).resolve()
        if cleaned.startswith(("firmware_assets/", "media_assets/")):
            chosen = (preview_root_res / cleaned).resolve()

    try:
        rel = chosen.relative_to(preview_root_res)
    except ValueError as exc:
        raise PortalBuildError(f"Asset {chosen} escapes preview root {preview_root_res}") from exc
    return rel.as_posix()


def normalize_voices(voices_raw: Any, *, preview_root: Path, manifest_dir: Path) -> list[dict[str, Any]]:
    """Normalize `voices_manifest.json` into a uniform list for Tab 5 & cross-linking."""
    if not voices_raw:
        return []

    raw_items: list[dict[str, Any]] = []
    if isinstance(voices_raw, list):
        raw_items = [x for x in voices_raw if isinstance(x, dict)]
    elif isinstance(voices_raw, dict):
        if isinstance(voices_raw.get("voices"), list):
            raw_items = [x for x in voices_raw["voices"] if isinstance(x, dict)]
        elif isinstance(voices_raw.get("clips"), list):
            raw_items = [x for x in voices_raw["clips"] if isinstance(x, dict)]
        elif isinstance(voices_raw.get("items"), list):
            raw_items = [x for x in voices_raw["items"] if isinstance(x, dict)]
        else:
            for section_key in ("guide", "action_guide", "game_rules", "game_prompts", "companion", "personality", "care", "care_phrases", "groups", "categories"):
                sec = voices_raw.get(section_key)
                if isinstance(sec, list):
                    for entry in sec:
                        if isinstance(entry, dict):
                            if isinstance(entry.get("items") or entry.get("clips"), list):
                                sub_cat = _first_str(entry, ("category", "group", "id"), section_key)
                                for sub in (entry.get("items") or entry.get("clips")):
                                    if isinstance(sub, dict):
                                        merged = {"category": sub_cat, **sub}
                                        raw_items.append(merged)
                            else:
                                raw_items.append({"category": section_key, **entry})
                elif isinstance(sec, dict):
                    for sub_k, sub_v in sec.items():
                        if isinstance(sub_v, list):
                            for sub in sub_v:
                                if isinstance(sub, dict):
                                    raw_items.append({"category": sub_k, **sub})

    normalized: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_items):
        clip_id = _first_int(item, ("id", "clip_id", "kps_id", "line_id"), idx + 1)
        raw_cat = _first_str(item, ("category", "group", "section", "kind"), "").lower()
        cat_key, cat_zh = _classify_voice_category(raw_cat, clip_id)

        raw_temp = _first_str(item, ("temperament", "personality", "persona"), "").lower()
        if raw_temp in ("好奇", "好奇型", "curious", "kcurious"):
            temp_key = "curious"
        elif raw_temp in ("温柔", "温柔型", "gentle", "kgentle"):
            temp_key = "gentle"
        elif raw_temp in ("活泼", "活泼型", "lively", "klively"):
            temp_key = "lively"
        else:
            temp_key = ""
        temp_zh = TEMPERAMENT_ZH_MAP.get(temp_key, _first_str(item, ("temperament_zh",), "全部"))

        audio_rel = resolve_asset_relpath(
            _first_str(item, ("audio", "wav", "file", "path", "clip")),
            preview_root=preview_root,
            manifest_dir=manifest_dir,
        )
        slug = _first_str(item, ("slug", "key", "name", "hint", "line", "scene"), "")
        when_zh = _first_str(item, ("when_zh", "trigger_zh", "scene_zh", "when", "trigger", "description", "note"), slug)
        text = _first_str(item, ("text", "text_zh", "transcript", "wording", "line_text"), "")

        games_list = item.get("games") or item.get("game_ids") or []
        if isinstance(games_list, int):
            games_list = [games_list]
        game_names = item.get("names") or item.get("game_names") or item.get("game_keys") or []
        if isinstance(game_names, str):
            game_names = [game_names]

        scene_str = _first_str(item, ("scene",), "")
        when_str = _first_str(item, ("when_zh", "trigger_zh", "scene_zh", "when", "trigger", "description", "note"), scene_str or slug)
        if scene_str and scene_str not in when_str:
            when_str = f"{scene_str} — {when_str}" if when_str else scene_str

        normalized.append(
            {
                "uid": f"{cat_key}_{clip_id}_{idx}",
                "id": clip_id,
                "slug": slug,
                "category": cat_key,
                "category_zh": cat_zh,
                "temperament": temp_key,
                "temperament_zh": temp_zh,
                "when_zh": when_str,
                "text": text,
                "audio": audio_rel,
                "tts_engine": _first_str(item, ("tts_engine", "provider"), ""),
                "voice_name": _first_str(item, ("voice_name", "voice"), ""),
                "voice_role": _first_str(item, ("voice_role",), ""),
                "rate": _first_str(item, ("rate",), ""),
                "approved": False,
                "status": _first_str(item, ("status",), "draft_for_parent_audition"),
                "hint": _first_str(item, ("hint", "action_hint", "scene"), ""),
                "games": [int(g) for g in games_list if isinstance(g, (int, str)) and str(g).isdigit()],
                "game_names": [str(n) for n in game_names],
            }
        )
    return normalized


def _classify_voice_category(raw_cat: str, clip_id: int | None) -> tuple[str, str]:
    if any(k in raw_cat for k in ("guide", "hint", "引导")):
        return "guide", "操作引导"
    if any(k in raw_cat for k in ("game", "rule", "prompt", "游戏", "规则")):
        return "game_rules", "游戏口头规则"
    if any(k in raw_cat for k in ("companion", "personal", "temperament", "daily", "陪伴", "性格")):
        return "companion", "三性格日常陪伴"
    if any(k in raw_cat for k in ("care", "week", "diary", "照顧", "照顾", "回顾")):
        return "care", "照顾与一周回顾"
    if clip_id is not None:
        if 750 <= clip_id <= 799:
            return "guide", "操作引导"
        if 600 <= clip_id <= 699:
            return "game_rules", "游戏口头规则"
        if 400 <= clip_id <= 499:
            return "companion", "三性格日常陪伴"
    return "care", "照顾与一周回顾"


def normalize_firmware(
    fw_raw: Any,
    *,
    voices: list[dict[str, Any]],
    game_rule_by_key: dict[str, Any] | None = None,
    voices_manifest_dir: Path | None = None,
    preview_root: Path,
    manifest_dir: Path,
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Normalize `firmware_assets/manifest.json` into screens + synth jukebox groups."""
    synth: dict[str, list[dict[str, Any]]] = {
        "melodies": [],
        "rhythms": [],
        "instruments": [],
        "guide_tones": [],
    }
    if not fw_raw:
        return [], synth

    raw_screens: list[dict[str, Any]] = []
    raw_audios: list[dict[str, Any]] = []

    if isinstance(fw_raw, list):
        for entry in fw_raw:
            if not isinstance(entry, dict):
                continue
            if _first_str(entry, ("image", "png", "screen", "bitmap")):
                raw_screens.append(entry)
            elif _first_str(entry, ("audio", "wav", "sound")):
                raw_audios.append(entry)
    elif isinstance(fw_raw, dict):
        for s_key in ("screens", "scenes", "images", "cards"):
            if isinstance(fw_raw.get(s_key), list):
                raw_screens.extend(x for x in fw_raw[s_key] if isinstance(x, dict))
        if isinstance(fw_raw.get("items"), list):
            for entry in fw_raw["items"]:
                if not isinstance(entry, dict):
                    continue
                if _first_str(entry, ("image", "png", "screen", "bitmap")):
                    raw_screens.append(entry)
                elif _first_str(entry, ("audio", "wav", "sound")):
                    raw_audios.append(entry)
        for a_key in ("audios", "sounds", "synth_audios", "synth_audio", "tracks", "clips"):
            if isinstance(fw_raw.get(a_key), list):
                raw_audios.extend(x for x in fw_raw[a_key] if isinstance(x, dict))
        if isinstance(fw_raw.get("synth"), dict):
            for sub_k, sub_v in fw_raw["synth"].items():
                if isinstance(sub_v, list):
                    for x in sub_v:
                        if isinstance(x, dict):
                            raw_audios.append({"category": sub_k, **x})
        for explicit_k in ("melodies", "songs", "rhythms", "percussions", "instruments", "guide_tones", "tones"):
            if isinstance(fw_raw.get(explicit_k), list):
                for x in fw_raw[explicit_k]:
                    if isinstance(x, dict):
                        raw_audios.append({"category": explicit_k, **x})

    # Normalize synth audio tracks
    seen_synth_paths: set[str] = set()
    for idx, aud in enumerate(raw_audios):
        audio_rel = resolve_asset_relpath(
            _first_str(aud, ("audio", "wav", "path", "file", "sound")),
            preview_root=preview_root,
            manifest_dir=manifest_dir,
        )
        if not audio_rel or audio_rel in seen_synth_paths:
            continue
        seen_synth_paths.add(audio_rel)
        cat_raw = _first_str(aud, ("category", "group", "kind", "type", "id"), "").lower()
        track = {
            "id": _first_str(aud, ("id", "slug", "name"), f"synth_{idx + 1}"),
            "title_zh": _first_str(aud, ("title_zh", "title", "name_zh", "label", "name"), f"合成音频 #{idx + 1}"),
            "subtitle_zh": _first_str(aud, ("subtitle_zh", "subtitle", "guide_tip_zh", "description", "note"), ""),
            "audio": audio_rel,
        }
        bucket = _classify_synth_bucket(cat_raw, track["id"], track["title_zh"], audio_rel)
        synth[bucket].append(track)

    rule_lookup = _build_game_rule_lookup(
        voices,
        game_rule_by_key=game_rule_by_key,
        preview_root=preview_root,
        voices_manifest_dir=voices_manifest_dir or manifest_dir,
    )
    guide_voice_lookup = _build_guide_voice_lookup(voices)

    screens: list[dict[str, Any]] = []
    for idx, scr in enumerate(raw_screens):
        image_rel = resolve_asset_relpath(
            _first_str(scr, ("image", "png", "path", "file", "screen")),
            preview_root=preview_root,
            manifest_dir=manifest_dir,
        )
        if not image_rel:
            continue
        audio_rel = resolve_asset_relpath(
            _first_str(scr, ("audio", "wav", "sound", "prompt_audio", "synth_audio")),
            preview_root=preview_root,
            manifest_dir=manifest_dir,
        )
        sid = _first_str(scr, ("id", "slug", "name"), f"screen_{idx + 1:03d}")
        raw_cat = _first_str(scr, ("category", "group", "section", "tab"), "")
        title_zh = _first_str(scr, ("title_zh", "title", "name_zh", "label"), sid)
        subtitle_zh = _first_str(scr, ("subtitle_zh", "subtitle", "description", "desc"), "")
        guide_tip_zh = _first_str(
            scr,
            ("guide_tip_zh", "tip_zh", "operation_zh", "how_to_play", "guide_tip", "control_tip"),
            "上下拨动右侧拨轮选择 → 短按进入/确认 → 长按返回上一级",
        )
        stars = _first_int(scr, ("stars", "star_count"), 0) or 0
        action_hint = _first_str(scr, ("action_hint", "hint"), "")

        tab1_group, cat_label = _classify_tab1_screen(raw_cat, sid, title_zh, subtitle_zh)
        tab2_group = ""
        if tab1_group == "game":
            tab2_group = _classify_tab2_game(raw_cat, sid, title_zh, subtitle_zh, stars)

        is_v10_new = bool(
            scr.get("is_new")
            or scr.get("v10_new")
            or tab2_group == "v10_brain"
            or tab1_group == "guide"
            or any(k in (sid + " " + title_zh).lower() for k in ("v10", "rhythm", "节奏乐队", "声音猜猜看", "p3", "年龄段", "麦克风开关"))
        )

        # Cross-link spoken game rule or Mandarin guide voice from voices_manifest
        rule_audio = resolve_asset_relpath(
            _first_str(scr, ("rule_audio", "voice_audio")),
            preview_root=preview_root,
            manifest_dir=manifest_dir,
        )
        rule_text = _first_str(scr, ("rule_text", "spoken_rule_zh"), "")
        if tab1_group == "game" and not rule_audio:
            matched_rule = _match_game_rule(scr, sid, title_zh, subtitle_zh, rule_lookup)
            if matched_rule:
                rule_audio = matched_rule["audio"]
                rule_text = matched_rule["text"] or rule_text

        guide_voice_audio = ""
        guide_voice_text = ""
        if tab1_group == "guide":
            matched_guide = _match_guide_voice(scr, action_hint, sid, audio_rel, guide_voice_lookup)
            if matched_guide:
                guide_voice_audio = matched_guide["audio"]
                guide_voice_text = matched_guide["text"]

        inferred_game_id = 0
        if tab1_group == "game" or tab2_group:
            inferred_game_id = _infer_screen_game_id(scr, sid, title_zh, subtitle_zh)

        screens.append(
            {
                "id": sid,
                "raw_category": raw_cat,
                "tab1_group": tab1_group,
                "tab2_group": tab2_group,
                "category_label": cat_label,
                "title_zh": title_zh,
                "subtitle_zh": subtitle_zh,
                "guide_tip_zh": guide_tip_zh,
                "image": image_rel,
                "audio": audio_rel,
                "stars": stars,
                "game_id": inferred_game_id,
                "is_v10_new": is_v10_new,
                "rule_audio": rule_audio,
                "rule_text": rule_text,
                "guide_voice_audio": guide_voice_audio,
                "guide_voice_text": guide_voice_text,
            }
        )

    return screens, synth


def _classify_synth_bucket(cat_raw: str, tid: str, title_zh: str, audio_rel: str) -> str:
    c = cat_raw.lower()
    if any(k in c for k in ("melody", "song", "儿歌")):
        return "melodies"
    if any(k in c for k in ("instrument", "timbre", "乐器")):
        return "instruments"
    if any(k in c for k in ("rhythm", "percussion", "节奏")):
        return "rhythms"
    if any(k in c for k in ("guide", "ui_tone", "tone", "fallback", "cue", "引导")):
        return "guide_tones"

    blob = f"{c} {tid} {title_zh} {audio_rel}".lower()
    if any(k in blob for k in ("rhythm", "percussion", "drum", "beat", "节奏", "沙锤")):
        return "rhythms"
    if any(k in blob for k in ("instrument", "timbre", "sound_music", "乐器", "钢琴", "小提琴", "木琴", "长笛", "小号", "吉他", "口琴", "手鼓", "大提琴")):
        return "instruments"
    if any(k in blob for k in ("guide", "fallback", "cue", "hint", "引导")):
        return "guide_tones"
    return "melodies"


def _classify_tab1_screen(raw_cat: str, sid: str, title: str, sub: str) -> tuple[str, str]:
    c = raw_cat.lower()
    blob = f"{c} {sid.lower()} {title} {sub}"
    if any(k in c for k in ("guide", "hint", "引导")) or sid.lower().startswith(("guide_", "hint_")):
        return "guide", "操作引导角标"
    if any(k in c for k in ("parent", "家长")) or sid.lower().startswith("parent"):
        return "parent", "家长菜单"
    if any(k in c for k in ("game", "play", "rhythm", "sound", "motion", "card", "star", "quiz", "游戏", "节奏", "声音")):
        return "game", "内置游戏与音乐"
    if any(k in c for k in ("care", "diary", "week", "sticker", "album", "bedtime", "routine", "book", "照顾", "回顾", "贴纸", "相册", "睡前", "日记", "沙漏", "书架")):
        return "care", "照顾·回顾·相册·睡前"
    if any(k in c for k in ("home", "growth", "stage", "dress", "wish", "首页", "成长", "装扮", "心愿")):
        return "home", "首页成长与心愿"

    # Fallback by full blob
    if any(k in blob for k in ("家长菜单", "作息音量", "年龄段", "本周只读")):
        return "parent", "家长菜单"
    if any(k in blob for k in ("角标", "防卡壳", "actionhint")):
        return "guide", "操作引导角标"
    if any(k in blob for k in ("洗澡", "梳毛", "挠痒", "选菜", "回顾", "贴纸", "相册", "睡前", "刷牙", "洗手", "书架")):
        return "care", "照顾·回顾·相册·睡前"
    if any(k in blob for k in ("迷宫", "翻牌", "星", "节奏", "声音猜猜", "滚球", "木头人", "摇骰子", "摇果树")):
        return "game", "内置游戏与音乐"
    return "home", "首页成长与心愿"


def _classify_tab2_game(raw_cat: str, sid: str, title: str, sub: str, stars: int) -> str:
    c = raw_cat.lower()
    if c in ("games_menu", "game_menu", "menu_stars"):
        return "stars"
    if c in ("games_v10_brain", "game_v10_brain", "v10_brain"):
        return "v10_brain"
    if c in ("rhythm_and_sound", "rhythm_sound"):
        return "rhythm_sound"
    if c in ("games_classic", "classic_expanded"):
        return "classic_expanded"

    blob = f"{raw_cat} {sid} {title} {sub}".lower()
    if stars > 0 or any(k in blob for k in ("star", "金边", "星角标", "二级菜单", "一级分类", "game_menu", "menu_")):
        return "stars"
    if any(k in blob for k in V10_BRAIN_GAME_KEYS) or any(
        k in blob for k in ("加一加", "比多少", "谁和大家不一样", "另一半", "先做什么", "空间方位", "懂情绪", "安全好习惯", "v10_brain", "brain")
    ):
        return "v10_brain"
    if any(
        k in blob
        for k in ("rhythm", "sound", "节奏", "声音猜猜", "滚球", "木头人", "天黑", "昼夜", "摇骰子", "摇果树", "吹蜡烛", "拍手", "躲猫猫", "体感", "motion")
    ):
        return "rhythm_sound"
    return "classic_expanded"


def _build_game_rule_lookup(
    voices: list[dict[str, Any]],
    *,
    game_rule_by_key: dict[str, Any] | None = None,
    preview_root: Path | None = None,
    voices_manifest_dir: Path | None = None,
) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    if isinstance(game_rule_by_key, dict) and preview_root and voices_manifest_dir:
        for g_key, info in game_rule_by_key.items():
            if not isinstance(info, dict):
                continue
            aud_rel = resolve_asset_relpath(
                _first_str(info, ("audio", "wav")),
                preview_root=preview_root,
                manifest_dir=voices_manifest_dir,
            )
            if aud_rel:
                entry = {
                    "audio": aud_rel,
                    "text": _first_str(info, ("text", "text_zh"), ""),
                    "id": _first_int(info, ("id", "kps_id"), 0) or 0,
                }
                lookup[f"key:{str(g_key).lower().replace('_', '')}"] = entry
    for v in voices:
        if v["category"] != "game_rules" or not v["audio"]:
            continue
        lookup[f"kps:{v['id']}"] = v
        if v["id"] >= 600:
            gid = v["id"] - 600
            lookup[f"gid:{gid}"] = v
            if gid == 21:
                lookup["gid:22"] = v
        for gid in v.get("games", []):
            lookup[f"gid:{gid}"] = v
        for gname in v.get("game_names", []):
            lookup[f"key:{gname.lower().replace('_', '')}"] = v
        if v["slug"]:
            lookup[f"key:{v['slug'].lower().replace('_', '')}"] = v
        lookup[f"title:{v['when_zh']}"] = v
    return lookup


def _infer_screen_game_id(
    scr: dict[str, Any],
    sid: str,
    title_zh: str,
    subtitle_zh: str,
) -> int:
    gid = _first_int(scr, ("game_id", "play_game_id", "rule_game_id", "content_id"))
    if gid and gid > 0:
        return gid
    blob_norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", f"{sid} {title_zh} {subtitle_zh}".lower())
    if any(k in blob_norm for k in ("memory6", "6牌翻牌", "6张翻牌", "记忆翻牌6")):
        return 22
    for enum_key, (mapped_gid, aliases) in GAME_ALIASES.items():
        if enum_key in blob_norm or any(a.lower().replace("_", "") in blob_norm for a in aliases):
            return 22 if enum_key == "memory6" else mapped_gid
    return 0


def _match_game_rule(
    scr: dict[str, Any],
    sid: str,
    title_zh: str,
    subtitle_zh: str,
    lookup: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if not lookup:
        return None
    gid = _first_int(scr, ("game_id", "play_game_id", "rule_game_id"))
    if gid and gid > 0 and f"gid:{gid}" in lookup:
        return lookup[f"gid:{gid}"]
    kps = _first_int(scr, ("rule_kps_id", "kps_id"))
    if kps and kps > 0 and f"kps:{kps}" in lookup:
        return lookup[f"kps:{kps}"]

    blob_norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", f"{sid} {title_zh} {subtitle_zh}".lower())
    for enum_key, (mapped_gid, aliases) in GAME_ALIASES.items():
        if enum_key in blob_norm or any(a.lower().replace("_", "") in blob_norm for a in aliases):
            if f"gid:{mapped_gid}" in lookup:
                return lookup[f"gid:{mapped_gid}"]
            if f"key:{enum_key}" in lookup:
                return lookup[f"key:{enum_key}"]
    return None


def _build_guide_voice_lookup(voices: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for v in voices:
        if v["category"] != "guide" or not v["audio"]:
            continue
        if v["slug"]:
            lookup[v["slug"].lower()] = v
        if v["hint"]:
            h_norm = v["hint"].lower().replace("_", "")
            lookup.setdefault(h_norm, v)
        lookup[f"id:{v['id']}"] = v
    return lookup


def _match_guide_voice(
    scr: dict[str, Any],
    action_hint: str,
    sid: str,
    audio_rel: str,
    lookup: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if not lookup:
        return None
    for text_probe in (audio_rel, sid):
        m = re.search(r"guide_(\d{3})", text_probe)
        if m and f"id:{m.group(1)}" in lookup:
            return lookup[f"id:{m.group(1)}"]
    hint_id = _first_int(scr, ("action_hint_id",))
    if hint_id and 1 <= hint_id <= 11 and f"id:{749 + hint_id}" in lookup:
        return lookup[f"id:{749 + hint_id}"]
    for candidate in (action_hint, sid):
        c_low = candidate.lower()
        if c_low in lookup:
            return lookup[c_low]
        c_compact = re.sub(r"^(guide_|hint_)", "", c_low).replace("_", "")
        if c_compact in lookup:
            return lookup[c_compact]
        mapped_slug = HINT_SLUG_MAP.get(c_compact) or HINT_SLUG_MAP.get(c_low)
        if mapped_slug and mapped_slug in lookup:
            return lookup[mapped_slug]
    for hint_key, slug in HINT_SLUG_MAP.items():
        if hint_key in sid.lower().replace("_", "") and slug in lookup:
            return lookup[slug]
    return None


def normalize_courses(courses_raw: Any, *, preview_root: Path, manifest_dir: Path) -> list[dict[str, Any]]:
    """Normalize `courses_manifest.json` into 9 KPG1 interactive courses."""
    if not courses_raw:
        return []
    raw_list: list[dict[str, Any]] = []
    if isinstance(courses_raw, list):
        raw_list = [x for x in courses_raw if isinstance(x, dict)]
    elif isinstance(courses_raw, dict):
        for k in ("courses", "units", "items", "packs"):
            if isinstance(courses_raw.get(k), list):
                raw_list = [x for x in courses_raw[k] if isinstance(x, dict)]
                break

    courses: list[dict[str, Any]] = []
    for idx, c in enumerate(raw_list):
        cid_str = _first_str(c, ("id", "course_id", "unit_id", "slug", "name"), f"course_{idx + 1}")
        content_id = _first_int(c, ("content_id", "pack_id"), 20021 + idx)
        item_dir_str = _first_str(c, ("dir", "course_dir", "folder"), "")
        item_dir = (manifest_dir / item_dir_str) if item_dir_str else None

        intro_obj = c.get("opening") if isinstance(c.get("opening"), dict) else (c.get("intro") if isinstance(c.get("intro"), dict) else {})
        intro_text = _first_str(c, ("intro_text", "opening_text", "welcome_text", "description"), "") or _first_str(intro_obj, ("text", "text_zh", "transcript"), "")
        intro_audio = resolve_asset_relpath(
            _first_str(c, ("intro_audio", "opening_audio", "welcome_audio")) or _first_str(intro_obj, ("audio", "wav", "file")),
            preview_root=preview_root,
            manifest_dir=manifest_dir,
            item_dir=item_dir,
        )

        feedback = _normalize_course_feedback(
            c.get("feedback") or c.get("feedback_slots") or c.get("result_clips") or c.get("slots") or {},
            preview_root=preview_root,
            manifest_dir=manifest_dir,
            item_dir=item_dir,
        )

        raw_rounds = c.get("rounds") or c.get("questions") or c.get("items") or []
        rounds: list[dict[str, Any]] = []
        for r_idx, r in enumerate(raw_rounds):
            if not isinstance(r, dict):
                continue
            prompt_image = resolve_asset_relpath(
                _first_str(r, ("screen_image", "prompt_image", "stem_image", "image", "question_image", "png")),
                preview_root=preview_root,
                manifest_dir=manifest_dir,
                item_dir=item_dir,
            )
            stem_card_image = resolve_asset_relpath(
                _first_str(r, ("question_image", "stem_image", "prompt_image")),
                preview_root=preview_root,
                manifest_dir=manifest_dir,
                item_dir=item_dir,
            )
            prompt_audio = resolve_asset_relpath(
                _first_str(r, ("prompt_audio", "stem_audio", "audio", "question_audio", "wav")),
                preview_root=preview_root,
                manifest_dir=manifest_dir,
                item_dir=item_dir,
            )
            prompt_text = _first_str(r, ("prompt_text", "prompt", "stem_text", "question", "text"), f"第 {r_idx + 1} 题")

            raw_opts = r.get("options") or r.get("choices") or r.get("cards") or []
            options: list[dict[str, Any]] = []
            inferred_correct: int | None = None
            for o_idx, opt in enumerate(raw_opts):
                if not isinstance(opt, dict):
                    continue
                if opt.get("correct") is True or opt.get("is_correct") is True:
                    inferred_correct = o_idx
                options.append(
                    {
                        "key": _first_str(opt, ("key", "id"), f"opt_{o_idx}"),
                        "label": _first_str(opt, ("label", "text", "title_zh", "title", "name"), f"选项 {o_idx + 1}"),
                        "image": resolve_asset_relpath(
                            _first_str(opt, ("image", "icon", "png", "file")),
                            preview_root=preview_root,
                            manifest_dir=manifest_dir,
                            item_dir=item_dir,
                        ),
                        "audio": resolve_asset_relpath(
                            _first_str(opt, ("audio", "wav", "sound")),
                            preview_root=preview_root,
                            manifest_dir=manifest_dir,
                            item_dir=item_dir,
                        ),
                    }
                )

            ans_idx = _first_int(r, ("answer_index", "correct_index", "correct_option", "answer"))
            if ans_idx is None and isinstance(r.get("answer"), str):
                ans_key = r["answer"].strip()
                for o_idx, o_item in enumerate(options):
                    if o_item["key"] == ans_key or o_item["label"] == ans_key:
                        ans_idx = o_idx
                        break
            if ans_idx is None:
                ans_idx = inferred_correct if inferred_correct is not None else 0

            rounds.append(
                {
                    "number": _first_int(r, ("number", "round", "index"), r_idx + 1),
                    "prompt_text": prompt_text,
                    "prompt_image": prompt_image,
                    "stem_card_image": stem_card_image,
                    "prompt_audio": prompt_audio,
                    "answer_index": ans_idx,
                    "options": options,
                }
            )

        is_new = bool(
            c.get("is_new")
            or c.get("v10_new")
            or (content_id is not None and content_id >= 20030)
            or cid_str.lower() in V10_NEW_COURSE_SLUGS
        )

        courses.append(
            {
                "id": cid_str,
                "content_id": content_id,
                "title_zh": _first_str(c, ("title_zh", "title", "name_zh", "name"), cid_str),
                "subtitle_zh": _first_str(c, ("subtitle_zh", "subtitle", "skill_name", "summary", "note"), ""),
                "is_new": is_new,
                "intro_text": intro_text,
                "intro_audio": intro_audio,
                "feedback": feedback,
                "rounds": rounds,
            }
        )
    return courses


def _normalize_course_feedback(
    fb_raw: Any,
    *,
    preview_root: Path,
    manifest_dir: Path,
    item_dir: Path | None,
) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    slot_aliases = {
        "correct": ("correct", "right", "praise", "good", "pass", "slot_0", "0"),
        "retry": ("retry", "try_again", "tryagain", "wrong", "encourage", "slot_1", "1"),
        "reveal": ("reveal", "show_answer", "answer", "hint", "slot_2", "2"),
        "quit": ("quit", "exit", "bye", "leave", "slot_3", "3"),
        "clear": ("clear", "complete", "completed", "finish", "done", "summary", "slot_4", "4"),
    }

    def _norm_slot(val: Any) -> dict[str, str] | None:
        if isinstance(val, str):
            return {
                "text": "",
                "audio": resolve_asset_relpath(val, preview_root=preview_root, manifest_dir=manifest_dir, item_dir=item_dir),
            }
        if isinstance(val, dict):
            return {
                "text": _first_str(val, ("text", "text_zh", "transcript", "label"), ""),
                "audio": resolve_asset_relpath(
                    _first_str(val, ("audio", "wav", "file", "path")),
                    preview_root=preview_root,
                    manifest_dir=manifest_dir,
                    item_dir=item_dir,
                ),
            }
        return None

    if isinstance(fb_raw, list):
        ordered_keys = ("correct", "retry", "reveal", "quit", "clear")
        for idx, entry in enumerate(fb_raw[:5]):
            if isinstance(entry, dict) and _first_str(entry, ("slot", "kind", "key")):
                sk = _first_str(entry, ("slot", "kind", "key")).lower()
                matched_target = None
                for target_k, aliases in slot_aliases.items():
                    if sk in aliases:
                        matched_target = target_k
                        break
                target = matched_target or ordered_keys[idx]
            else:
                target = ordered_keys[idx]
            parsed = _norm_slot(entry)
            if parsed:
                out[target] = parsed
    elif isinstance(fb_raw, dict):
        lowered = {str(k).lower(): v for k, v in fb_raw.items()}
        for target_k, aliases in slot_aliases.items():
            for alias in aliases:
                if alias in lowered:
                    parsed = _norm_slot(lowered[alias])
                    if parsed:
                        out[target_k] = parsed
                        break
            if target_k not in out:
                txt = lowered.get(f"{target_k}_text") or lowered.get(f"{aliases[1]}_text")
                aud = lowered.get(f"{target_k}_audio") or lowered.get(f"{aliases[1]}_audio")
                if txt or aud:
                    out[target_k] = {
                        "text": str(txt or ""),
                        "audio": resolve_asset_relpath(aud, preview_root=preview_root, manifest_dir=manifest_dir, item_dir=item_dir),
                    }
    return out


def normalize_books(books_raw: Any, *, preview_root: Path, manifest_dir: Path) -> list[dict[str, Any]]:
    """Normalize `books_manifest.json` including KPB2 v4 interactive & branching books."""
    if not books_raw:
        return []
    raw_list: list[dict[str, Any]] = []
    if isinstance(books_raw, list):
        raw_list = [x for x in books_raw if isinstance(x, dict)]
    elif isinstance(books_raw, dict):
        for k in ("books", "stories", "items", "packs"):
            if isinstance(books_raw.get(k), list):
                raw_list = [x for x in books_raw[k] if isinstance(x, dict)]
                break

    books: list[dict[str, Any]] = []
    for idx, b in enumerate(raw_list):
        bid = _first_str(b, ("id", "book_id", "slug", "name"), f"book_{idx + 1}")
        content_id = _first_int(b, ("content_id", "pack_id"), 1001 + idx)
        title_zh = _first_str(b, ("title_zh", "title", "name_zh", "name"), bid)
        item_dir_str = _first_str(b, ("dir", "book_dir", "folder"), "")
        item_dir = (manifest_dir / item_dir_str) if item_dir_str else None

        raw_pages = b.get("pages") or []
        pages: list[dict[str, Any]] = []
        has_branch = False
        has_quiz = False
        has_kpb4 = False

        for p_idx, p in enumerate(raw_pages):
            if not isinstance(p, dict):
                continue
            p_num = _first_int(p, ("number", "page", "index"), p_idx + 1) or (p_idx + 1)
            img_rel = resolve_asset_relpath(
                _first_str(p, ("image", "before_image", "before", "grey_image", "png", "file")),
                preview_root=preview_root,
                manifest_dir=manifest_dir,
                item_dir=item_dir,
            )
            mono_rel = resolve_asset_relpath(
                _first_str(p, ("mono_image", "image_1bit", "bw_image", "mono")),
                preview_root=preview_root,
                manifest_dir=manifest_dir,
                item_dir=item_dir,
            )
            aud_rel = resolve_asset_relpath(
                _first_str(p, ("audio", "narration_audio", "wav", "sound")),
                preview_root=preview_root,
                manifest_dir=manifest_dir,
                item_dir=item_dir,
            )

            # Next page pointer (supporting branching confluence or explicit "end")
            raw_next = p.get("next_page") if "next_page" in p else p.get("next", p.get("goto"))
            next_page: int | str | None = None
            if isinstance(raw_next, str) and raw_next.strip().lower() == "end":
                next_page = "end"
            elif isinstance(raw_next, int):
                next_page = raw_next
            elif isinstance(raw_next, str) and raw_next.strip().isdigit():
                next_page = int(raw_next.strip())
            elif p.get("is_ending") is True:
                next_page = "end"

            # KPB2 v4 in-page action (shake / face_down / dial_turn)
            interaction = _extract_page_interaction(
                p,
                before_image=img_rel,
                preview_root=preview_root,
                manifest_dir=manifest_dir,
                item_dir=item_dir,
            )
            if interaction:
                has_kpb4 = True

            # Branches & Questions
            branches, branch_prompt, branch_audio, questions = _extract_branches_and_questions(
                p,
                preview_root=preview_root,
                manifest_dir=manifest_dir,
                item_dir=item_dir,
            )
            if branches:
                has_branch = True
            if questions:
                has_quiz = True

            pages.append(
                {
                    "number": p_num,
                    "text": _first_str(p, ("text", "narration", "caption", "text_zh"), ""),
                    "image": img_rel,
                    "mono_image": mono_rel,
                    "audio": aud_rel,
                    "next_page": next_page,
                    "interaction": interaction,
                    "branch_prompt": branch_prompt,
                    "branch_audio": branch_audio,
                    "branches": branches,
                    "questions": questions,
                }
            )

        raw_pos = " ".join(
            str(x)
            for x in (
                b.get("positioning"),
                b.get("kind"),
                b.get("book_type"),
                b.get("category"),
                " ".join(b.get("tags", [])) if isinstance(b.get("tags"), list) else b.get("tags", ""),
                b.get("note", ""),
                title_zh,
            )
            if x
        )
        is_bedtime = (
            any(k in raw_pos.lower() for k in ("睡前", "晚安", "睡觉", "怎么睡", "bedtime", "sleep", "moon"))
            or (not has_branch and not has_quiz and not has_kpb4 and "睡" in title_zh)
        )
        is_new = bool(
            b.get("is_new")
            or b.get("v10_new")
            or (content_id in V10_NEW_BOOK_IDS)
            or (bid.lower() in V10_NEW_BOOK_SLUGS)
            or has_kpb4
        )

        if b.get("interactive") is True:
            has_kpb4 = True

        tags: list[str] = []
        filter_keys: list[str] = []
        if has_kpb4:
            tags.append("✨ 机关互动")
            filter_keys.append("kpb4")
        if has_branch:
            tags.append("分支选择绘本")
            filter_keys.append("branch")
        if has_quiz:
            tags.append("页内理解/互动题")
            filter_keys.append("quiz")
        if is_bedtime or (not has_kpb4 and not has_branch and not has_quiz):
            tags.append("睡前轻柔共读")
            filter_keys.append("bedtime")
        if is_new:
            filter_keys.append("new")

        cover_rel = resolve_asset_relpath(
            _first_str(b, ("cover_image", "cover", "thumbnail")),
            preview_root=preview_root,
            manifest_dir=manifest_dir,
            item_dir=item_dir,
        )
        series_raw = b.get("series") if isinstance(b.get("series"), dict) else None
        books.append(
            {
                "id": bid,
                "content_id": content_id,
                "title_zh": title_zh,
                "cover_image": cover_rel or (pages[0]["image"] if pages else ""),
                "note": _first_str(b, ("note", "positioning", "category_zh", "summary", "description", "subtitle_zh"), " · ".join(tags)),
                "is_new": is_new,
                "interactive": has_kpb4,
                "series": series_raw,
                "tts_engine": _first_str(b, ("tts_engine",), ""),
                "voice_name": _first_str(b, ("voice_name", "voice"), ""),
                "tags": tags,
                "filter_keys": filter_keys,
                "pages": pages,
            }
        )
    return books


def _extract_page_interaction(
    page: dict[str, Any],
    *,
    before_image: str,
    preview_root: Path,
    manifest_dir: Path,
    item_dir: Path | None,
) -> dict[str, Any] | None:
    act_raw = page.get("action") or page.get("interaction") or page.get("kpb4_action")
    act_dict = act_raw if isinstance(act_raw, dict) else {}
    action_name = ""
    if isinstance(act_raw, str):
        action_name = act_raw.strip().lower()
    elif isinstance(act_dict, dict):
        action_name = _first_str(act_dict, ("action", "kind", "type"), "").lower()

    after_img = resolve_asset_relpath(
        _first_str(page, ("after_reveal_image", "after_reveal", "reveal_image", "after_image"))
        or _first_str(act_dict, ("after_reveal_image", "after_reveal", "reveal_image", "after_image", "image")),
        preview_root=preview_root,
        manifest_dir=manifest_dir,
        item_dir=item_dir,
    )
    if not action_name and not after_img:
        return None

    if action_name in ("flip", "flip_down", "facedown"):
        action_name = "face_down"
    elif action_name in ("dial", "turn", "wheel", "dialturn"):
        action_name = "dial_turn"
    elif not action_name:
        action_name = "shake"

    reveal_aud = resolve_asset_relpath(
        _first_str(page, ("reveal_audio", "after_audio", "action_audio"))
        or _first_str(act_dict, ("reveal_audio", "audio", "wav")),
        preview_root=preview_root,
        manifest_dir=manifest_dir,
        item_dir=item_dir,
    )
    default_lbl, default_hint = ACTION_META_ZH.get(action_name, ("页内互动", "点击下方模拟按钮体验揭示画面变化"))
    return {
        "action": action_name,
        "label_zh": _first_str(page, ("action_label_zh", "button_label_zh"), "") or _first_str(act_dict, ("button_label_zh", "label_zh", "title_zh"), default_lbl),
        "hint_zh": _first_str(page, ("action_hint_zh", "instruction_zh", "interaction_tip_zh"), "") or _first_str(act_dict, ("instruction_zh", "hint_zh", "description"), default_hint),
        "before_image": before_image,
        "after_image": after_img,
        "reveal_audio": reveal_aud,
    }


def _extract_branches_and_questions(
    page: dict[str, Any],
    *,
    preview_root: Path,
    manifest_dir: Path,
    item_dir: Path | None,
) -> tuple[list[dict[str, Any]], str, str, list[dict[str, Any]]]:
    branches: list[dict[str, Any]] = []
    branch_prompt = _first_str(page, ("branch_prompt", "choice_prompt"), "")
    branch_audio = resolve_asset_relpath(
        _first_str(page, ("branch_audio", "choice_audio")),
        preview_root=preview_root,
        manifest_dir=manifest_dir,
        item_dir=item_dir,
    )

    raw_branches = page.get("branches") or page.get("choices") or []
    if isinstance(raw_branches, list):
        for b_idx, br in enumerate(raw_branches):
            if not isinstance(br, dict):
                continue
            target = _first_int(br, ("target_page", "goto", "next_page", "page", "target"))
            if target is None:
                continue
            branches.append(
                {
                    "key": _first_str(br, ("key", "id"), f"br_{b_idx}"),
                    "label": _first_str(br, ("label", "text", "title_zh", "title"), f"路线 {b_idx + 1}"),
                    "image": resolve_asset_relpath(
                        _first_str(br, ("image", "icon", "png")),
                        preview_root=preview_root,
                        manifest_dir=manifest_dir,
                        item_dir=item_dir,
                    ),
                    "audio": resolve_asset_relpath(
                        _first_str(br, ("audio", "wav")),
                        preview_root=preview_root,
                        manifest_dir=manifest_dir,
                        item_dir=item_dir,
                    ),
                    "target_page": target,
                }
            )

    raw_q_list: list[dict[str, Any]] = []
    if isinstance(page.get("questions"), list):
        raw_q_list.extend(x for x in page["questions"] if isinstance(x, dict))
    if isinstance(page.get("question"), dict):
        raw_q_list.append(page["question"])
    if isinstance(page.get("quiz"), dict):
        raw_q_list.append(page["quiz"])

    questions: list[dict[str, Any]] = []
    for q in raw_q_list:
        q_prompt = _first_str(q, ("prompt", "prompt_text", "question", "text"), "")
        q_audio = resolve_asset_relpath(
            _first_str(q, ("prompt_audio", "audio", "wav")),
            preview_root=preview_root,
            manifest_dir=manifest_dir,
            item_dir=item_dir,
        )
        raw_opts = q.get("options") or q.get("choices") or []
        opts_with_goto = [op for op in raw_opts if isinstance(op, dict) and _first_int(op, ("goto", "target_page", "next_page")) is not None]
        if opts_with_goto and not branches:
            branch_prompt = branch_prompt or q_prompt
            branch_audio = branch_audio or q_audio
            for o_idx, op in enumerate(opts_with_goto):
                branches.append(
                    {
                        "key": _first_str(op, ("key", "id"), f"br_{o_idx}"),
                        "label": _first_str(op, ("label", "text", "title"), f"选项 {o_idx + 1}"),
                        "image": resolve_asset_relpath(
                            _first_str(op, ("image", "icon", "png")),
                            preview_root=preview_root,
                            manifest_dir=manifest_dir,
                            item_dir=item_dir,
                        ),
                        "audio": resolve_asset_relpath(
                            _first_str(op, ("audio", "wav")),
                            preview_root=preview_root,
                            manifest_dir=manifest_dir,
                            item_dir=item_dir,
                        ),
                        "target_page": _first_int(op, ("goto", "target_page", "next_page")) or 1,
                    }
                )
            continue

        is_like = (
            bool(q.get("like_topic"))
            or str(q.get("kind", "")).lower() in ("like", "preference")
            or any(isinstance(op, dict) and op.get("like") is True for op in raw_opts)
        )
        ans_idx = _first_int(q, ("answer_index", "correct_index", "answer"))
        q_opts: list[dict[str, Any]] = []
        for o_idx, op in enumerate(raw_opts):
            if not isinstance(op, dict):
                continue
            is_corr = bool(op.get("correct") is True or op.get("is_correct") is True or (ans_idx is not None and o_idx == ans_idx))
            if is_corr and ans_idx is None:
                ans_idx = o_idx
            q_opts.append(
                {
                    "key": _first_str(op, ("key", "id"), f"opt_{o_idx}"),
                    "label": _first_str(op, ("label", "text", "title"), f"选项 {o_idx + 1}"),
                    "image": resolve_asset_relpath(
                        _first_str(op, ("image", "icon", "png")),
                        preview_root=preview_root,
                        manifest_dir=manifest_dir,
                        item_dir=item_dir,
                    ),
                    "audio": resolve_asset_relpath(
                        _first_str(op, ("audio", "wav")),
                        preview_root=preview_root,
                        manifest_dir=manifest_dir,
                        item_dir=item_dir,
                    ),
                    "is_correct": is_corr,
                }
            )
        questions.append(
            {
                "prompt": q_prompt,
                "audio": q_audio,
                "kind": "like" if is_like else "quiz",
                "like_topic": _first_str(q, ("like_topic", "topic", "preference_slot"), ""),
                "answer_index": None if is_like else ans_idx,
                "options": q_opts,
            }
        )

    return branches, branch_prompt, branch_audio, questions


def normalize_flashcards(
    raw: Any,
    *,
    preview_root: Path,
    manifest_dir: Path,
) -> dict[str, Any]:
    """Normalize optional `flashcards_manifest.json` (V18 English + Hanzi + Poetry KEP1 cards)."""
    if not isinstance(raw, dict):
        return {"packs": [], "cards": [], "group_counts": {}}
    raw_cards = raw.get("cards")
    if not isinstance(raw_cards, list) or not raw_cards:
        return {"packs": [], "cards": [], "group_counts": {}}

    cards: list[dict[str, Any]] = []
    group_counts: dict[str, int] = {}
    for idx, item in enumerate(raw_cards):
        if not isinstance(item, dict):
            continue
        img_rel = resolve_asset_relpath(
            item.get("image"),
            preview_root=preview_root,
            manifest_dir=manifest_dir,
        )
        en_rel = resolve_asset_relpath(
            item.get("audio_en"),
            preview_root=preview_root,
            manifest_dir=manifest_dir,
        )
        zh_rel = resolve_asset_relpath(
            item.get("audio_zh"),
            preview_root=preview_root,
            manifest_dir=manifest_dir,
        )
        art_group = str(item.get("art_group") or "openmoji")
        group_counts[art_group] = group_counts.get(art_group, 0) + 1
        cards.append(
            {
                "id": str(item.get("id") or f"fc_{idx}"),
                "pack_id": str(item.get("pack_id") or ""),
                "pack_order": int(item.get("pack_order") or 0),
                "pack_slug": str(item.get("pack_slug") or ""),
                "pack_title_en": str(item.get("pack_title_en") or ""),
                "pack_title_zh": str(item.get("pack_title_zh") or ""),
                "index": int(item.get("index") or 0),
                "unit": int(item.get("unit") or 1),
                "slot": int(item.get("slot") or 1),
                "word_en": str(item.get("word_en") or ""),
                "word_zh": str(item.get("word_zh") or ""),
                "sub_en": str(item.get("sub_en") or ""),
                "art_spec": str(item.get("art_spec") or ""),
                "art_group": art_group,
                "art_label_zh": str(item.get("art_label_zh") or art_group),
                "is_v18_new": bool(item.get("is_v18_new", False)),
                "image": img_rel,
                "audio_en": en_rel,
                "audio_zh": zh_rel,
            }
        )

    packs: list[dict[str, Any]] = []
    raw_packs = raw.get("packs")
    if isinstance(raw_packs, list):
        for p in raw_packs:
            if not isinstance(p, dict):
                continue
            packs.append(
                {
                    "order": int(p.get("order") or 0),
                    "pack_id": str(p.get("pack_id") or ""),
                    "slug": str(p.get("slug") or ""),
                    "title_en": str(p.get("title_en") or ""),
                    "title_zh": str(p.get("title_zh") or ""),
                    "kind": str(p.get("kind") or "english"),
                    "word_count": int(p.get("word_count") or 0),
                    "unit_count": int(p.get("unit_count") or 0),
                    "v18_count": int(p.get("v18_count") or 0),
                    "source_kep": str(p.get("source_kep") or ""),
                }
            )
    return {"packs": packs, "cards": cards, "group_counts": group_counts}


def collect_referenced_assets(node: Any) -> tuple[set[str], set[str]]:
    """Walk normalized portal_data recursively and return (png_paths, wav_paths)."""
    pngs: set[str] = set()
    wavs: set[str] = set()
    if isinstance(node, dict):
        for k, v in node.items():
            if k in ("art_spec", "source_kep"):
                continue
            sub_p, sub_w = collect_referenced_assets(v)
            pngs.update(sub_p)
            wavs.update(sub_w)
    elif isinstance(node, list):
        for item in node:
            sub_p, sub_w = collect_referenced_assets(item)
            pngs.update(sub_p)
            wavs.update(sub_w)
    elif isinstance(node, str):
        if ":" in node:
            return pngs, wavs
        low = node.lower()
        if low.endswith(".png") and ("/" in node or node.endswith(".png")):
            pngs.add(node)
        elif low.endswith(".wav") and ("/" in node or node.endswith(".wav")):
            wavs.add(node)
    return pngs, wavs


def inspect_png_header(path: Path) -> tuple[int, int]:
    """Validate PNG signature and return (width, height) from IHDR."""
    if not path.is_file():
        raise PortalBuildError(f"Missing PNG file: {path}")
    size = path.stat().st_size
    if size < 24:
        raise PortalBuildError(f"Empty or truncated PNG ({size} B): {path}")
    with path.open("rb") as fp:
        head = fp.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise PortalBuildError(f"Invalid PNG header: {path}")
    width, height = struct.unpack(">II", head[16:24])
    if width <= 0 or height <= 0:
        raise PortalBuildError(f"Invalid PNG dimensions {width}x{height}: {path}")
    return width, height


def inspect_wav_header(path: Path) -> int:
    """Validate RIFF/WAVE header and non-trivial payload (> 44 bytes)."""
    if not path.is_file():
        raise PortalBuildError(f"Missing WAV file: {path}")
    size = path.stat().st_size
    if size <= 44:
        raise PortalBuildError(f"WAV file has no audio payload ({size} B <= 44 B): {path}")
    with path.open("rb") as fp:
        head = fp.read(12)
    if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        raise PortalBuildError(f"Invalid RIFF/WAVE header: {path}")
    return size


def extract_inline_js_blocks(html_text: str) -> list[str]:
    """Return executable <script> blocks (excluding application/json data blocks)."""
    pattern = re.compile(r"<script([^>]*)>(.*?)</script>", re.IGNORECASE | re.DOTALL)
    blocks: list[str] = []
    for attrs, body in pattern.findall(html_text):
        if "application/json" in attrs.lower():
            continue
        if "src=" in attrs.lower():
            continue
        blocks.append(body)
    return blocks


def extract_embedded_portal_data(html_text: str) -> dict[str, Any]:
    """Parse `<script id="portal-data" type="application/json">` from index.html."""
    match = re.search(
        r'<script\s+id="portal-data"\s+type="application/json">(.*?)</script>',
        html_text,
        flags=re.DOTALL,
    )
    if not match:
        raise PortalBuildError("Missing <script id=\"portal-data\" type=\"application/json\"> in index.html")
    return json.loads(match.group(1))


def check_js_syntax_with_node(html_text: str) -> bool:
    """Validate all inline JS blocks via `node --check` if Node.js is installed."""
    node_bin = shutil.which("node")
    if not node_bin:
        return False
    blocks = extract_inline_js_blocks(html_text)
    if not blocks:
        raise PortalBuildError("No inline JavaScript block found in HTML")
    with tempfile.TemporaryDirectory(prefix="v10_portal_js_") as tmp_dir:
        for idx, js_code in enumerate(blocks):
            js_file = Path(tmp_dir) / f"inline_{idx}.js"
            js_file.write_text(js_code, encoding="utf-8")
            proc = subprocess.run(
                [node_bin, "--check", str(js_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                raise PortalBuildError(f"node --check failed on inline_{idx}.js:\n{proc.stderr}")
    return True


def build_portal(
    preview_root: Path,
    *,
    firmware_dir: Path | None = None,
    media_dir: Path | None = None,
    firmware_manifest: Path | None = None,
    courses_manifest: Path | None = None,
    books_manifest: Path | None = None,
    voices_manifest: Path | None = None,
    flashcards_manifest: Path | None = None,
    output_html: Path | None = None,
    output_json: Path | None = None,
    strict: bool = True,
) -> dict[str, Any]:
    """Build `<preview_root>/index.html` and `<preview_root>/portal_data.json`."""
    preview_root = Path(preview_root).resolve()
    preview_root.mkdir(parents=True, exist_ok=True)

    fw_base = Path(firmware_dir).resolve() if firmware_dir else (preview_root / "firmware_assets")
    media_base = Path(media_dir).resolve() if media_dir else (preview_root / "media_assets")

    fw_path = firmware_manifest or (fw_base / "manifest.json")
    courses_path = courses_manifest or (media_base / "courses_manifest.json")
    books_path = books_manifest or (media_base / "books_manifest.json")
    voices_path = voices_manifest or (media_base / "voices_manifest.json")
    flashcards_path = flashcards_manifest or (media_base / "flashcards_manifest.json")

    if strict:
        missing_manifests = [p for p in (fw_path, courses_path, books_path, voices_path) if not p.is_file()]
        if missing_manifests:
            raise PortalBuildError(f"Missing required manifest(s): {[str(p) for p in missing_manifests]}")

    voices_raw = _load_json_if_exists(voices_path)
    fw_raw = _load_json_if_exists(fw_path)
    courses_raw = _load_json_if_exists(courses_path)
    books_raw = _load_json_if_exists(books_path)
    flashcards_raw = _load_json_if_exists(flashcards_path)

    game_rule_map = voices_raw.get("game_rule_by_key") if isinstance(voices_raw, dict) else None
    voices = normalize_voices(voices_raw, preview_root=preview_root, manifest_dir=voices_path.parent)
    screens, synth = normalize_firmware(
        fw_raw,
        voices=voices,
        game_rule_by_key=game_rule_map if isinstance(game_rule_map, dict) else None,
        voices_manifest_dir=voices_path.parent,
        preview_root=preview_root,
        manifest_dir=fw_path.parent,
    )
    courses = normalize_courses(courses_raw, preview_root=preview_root, manifest_dir=courses_path.parent)
    books = normalize_books(books_raw, preview_root=preview_root, manifest_dir=books_path.parent)
    flashcards = normalize_flashcards(
        flashcards_raw,
        preview_root=preview_root,
        manifest_dir=flashcards_path.parent,
    )

    rule_game_count = (
        len(game_rule_map)
        if isinstance(game_rule_map, dict) and game_rule_map
        else sum(1 for v in voices if v["category"] == "game_rules")
    )
    game_screens_count = sum(1 for s in screens if s["tab1_group"] == "game")
    distinct_games = rule_game_count if rule_game_count > 0 else game_screens_count

    tts_engine_meta = _first_str(voices_raw, ("tts_engine", "tts_backend"), "") if isinstance(voices_raw, dict) else ""
    voice_name_meta = _first_str(voices_raw, ("voice_name", "voice"), "") if isinstance(voices_raw, dict) else ""

    portal_data: dict[str, Any] = {
        "meta": {
            "schema": "tuantuan_v10_preview_portal_v1",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "title": "团团智能宠物 V9–V10 全景画面与课程绘本试听检阅台",
            "tts_engine": tts_engine_meta,
            "voice_name": voice_name_meta,
        },
        "stats": {},
        "screens": screens,
        "synth": synth,
        "courses": courses,
        "books": books,
        "voices": voices,
        "flashcards": flashcards,
    }

    png_refs, wav_refs = collect_referenced_assets(portal_data)
    portal_data["stats"] = {
        "total_screens": len(screens),
        "total_games": distinct_games,
        "total_game_screens": game_screens_count,
        "total_melodies": len(synth["melodies"]),
        "total_rhythms": len(synth["rhythms"]),
        "total_instruments": len(synth["instruments"]),
        "total_guide_tones": len(synth["guide_tones"]),
        "total_courses": len(courses),
        "total_course_rounds": sum(len(c["rounds"]) for c in courses),
        "total_books": len(books),
        "total_interactive_books": sum(1 for b in books if "kpb4" in b.get("filter_keys", [])),
        "total_book_pages": sum(len(b["pages"]) for b in books),
        "total_voices": len(voices),
        "total_flashcards": len(flashcards["cards"]),
        "total_v18_flashcards": sum(1 for c in flashcards["cards"] if c.get("is_v18_new")),
        "total_flashcard_packs": len(flashcards["packs"]),
        "total_png_files": len(png_refs),
        "total_wav_files": len(wav_refs),
    }

    target_json = output_json or (preview_root / "portal_data.json")
    target_html = output_html or (preview_root / "index.html")
    target_json.parent.mkdir(parents=True, exist_ok=True)
    target_html.parent.mkdir(parents=True, exist_ok=True)

    target_json.write_text(json.dumps(portal_data, ensure_ascii=False, indent=2), encoding="utf-8")
    html_text = render_portal_html(portal_data)
    target_html.write_text(html_text, encoding="utf-8")

    return verify_portal_directory(
        preview_root,
        html_path=target_html,
        json_path=target_json,
        strict_files=strict,
    )


def verify_portal_directory(
    preview_root: Path,
    *,
    html_path: Path | None = None,
    json_path: Path | None = None,
    strict_files: bool = True,
) -> dict[str, Any]:
    """Verify embedded/external JSON parity, inline JS syntax, and 100% PNG/WAV integrity."""
    preview_root = Path(preview_root).resolve()
    target_html = html_path or (preview_root / "index.html")
    target_json = json_path or (preview_root / "portal_data.json")

    if not target_html.is_file():
        raise PortalBuildError(f"Missing portal HTML: {target_html}")
    if not target_json.is_file():
        raise PortalBuildError(f"Missing portal_data.json: {target_json}")

    html_text = target_html.read_text(encoding="utf-8")
    embedded = extract_embedded_portal_data(html_text)
    external = json.loads(target_json.read_text(encoding="utf-8"))
    if embedded != external:
        raise PortalBuildError("Embedded <script id=\"portal-data\"> differs from portal_data.json")

    for book in embedded.get("books", []):
        for page in book.get("pages", []):
            inter = page.get("interaction")
            if isinstance(inter, dict):
                if not inter.get("after_image"):
                    raise PortalBuildError(
                        f"Book {book.get('id')!r} page {page.get('number')} interaction missing after_image"
                    )
                if not inter.get("before_image"):
                    raise PortalBuildError(
                        f"Book {book.get('id')!r} page {page.get('number')} interaction missing before_image"
                    )

    node_checked = check_js_syntax_with_node(html_text)
    png_refs, wav_refs = collect_referenced_assets(embedded)

    for rel in sorted(png_refs | wav_refs):
        if "\\" in rel or ".." in PurePosixPath(rel).parts or rel.startswith("/"):
            raise PortalBuildError(f"Illegal relative asset path in portal_data: {rel!r}")

    if strict_files:
        for png_rel in sorted(png_refs):
            inspect_png_header(preview_root / png_rel)
        for wav_rel in sorted(wav_refs):
            inspect_wav_header(preview_root / wav_rel)

    return {
        "preview_root": str(preview_root),
        "index_html": str(target_html),
        "portal_data_json": str(target_json),
        "node_js_checked": node_checked,
        "verified_png_count": len(png_refs),
        "verified_wav_count": len(wav_refs),
        "broken_links": 0,
        "stats": embedded.get("stats", {}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--preview-root",
        "--root",
        "--output-dir",
        dest="preview_root",
        type=Path,
        default=DEFAULT_PREVIEW_ROOT,
        help="Preview bundle root containing firmware_assets/ and media_assets/",
    )
    parser.add_argument("--firmware-dir", type=Path, default=None, help="Directory containing firmware manifest.json")
    parser.add_argument("--media-dir", type=Path, default=None, help="Directory containing courses/books/voices manifests")
    parser.add_argument("--firmware-manifest", type=Path, default=None)
    parser.add_argument("--courses-manifest", type=Path, default=None)
    parser.add_argument("--books-manifest", type=Path, default=None)
    parser.add_argument("--voices-manifest", type=Path, default=None)
    parser.add_argument("--flashcards-manifest", type=Path, default=None)
    parser.add_argument("--output-html", type=Path, default=None)
    parser.add_argument("--output-json", type=Path, default=None)
    parser.add_argument(
        "--allow-missing",
        action="store_true",
        help="Allow missing manifests or media files (for dry-run scaffolding only)",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Only verify existing index.html, portal_data.json, JS syntax, and PNG/WAV files",
    )
    args = parser.parse_args(argv)

    if args.verify_only:
        report = verify_portal_directory(
            args.preview_root,
            html_path=args.output_html,
            json_path=args.output_json,
            strict_files=not args.allow_missing,
        )
    else:
        report = build_portal(
            args.preview_root,
            firmware_dir=args.firmware_dir,
            media_dir=args.media_dir,
            firmware_manifest=args.firmware_manifest,
            courses_manifest=args.courses_manifest,
            books_manifest=args.books_manifest,
            voices_manifest=args.voices_manifest,
            flashcards_manifest=args.flashcards_manifest,
            output_html=args.output_html,
            output_json=args.output_json,
            strict=not args.allow_missing,
        )

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
