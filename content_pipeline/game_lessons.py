"""Original preschool math exercises using the firmware's existing KPG1 art.

The mathematical teaching patterns overlap with general activities in GCompris
(enumeration, matching) but this module copies NO GCompris code or assets.
Everything emitted is DRAFT until an adult reviews the recordings and answers.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

from content_pipeline.schema import ContentError, canonical_json, write_json
from tools import game_pack

SCHEMA = "GAMELESSON1"
LESSON_UID = "preschool.shapes_and_numbers.v1"
LESSON_ID = 20001
POST_OFFICE = ("preschool.post_office_cards.v1", "post_office_cards", 20021, "邮局卡片")
ANIMAL_SOUNDS = ("preschool.animal_sounds.v1", "animal_listen", 20022, "听声找动物")
PICTURE_COUNT = ("preschool.picture_count.v1", "picture_count", 20023, "看图数一数")
V10_COURSES = {
    "shapes_stars": (
        "preschool.shapes_and_stars.v1", "shapes_stars", 20031,
        "认识图形与配对进阶", "math.shapes_basic", "match_shape",
    ),
    "size_compare": (
        "preschool.big_small_compare.v1", "size_compare", 20032,
        "大小比较与观察力", "math.size_compare", "big_small",
    ),
    "count_plus": (
        "preschool.counting_1_to_5_plus.v1", "count_plus", 20033,
        "数感进阶：点数与对应", "math.count_1_5", "count",
    ),
    "animal_habits": (
        "preschool.animal_friends_habits.v1", "animal_habits", 20034,
        "小动物朋友与生活习性", "science.animal_habits", "match_shape",
    ),
    "block_tower": (
        "preschool.block_tower_math.v1", "block_tower", 20035,
        "积木高塔：多一个与少一个", "math.more_less", "count",
    ),
    "good_habits": (
        "preschool.daily_good_habits.v1", "good_habits", 20036,
        "团团好习惯课堂", "social.daily_habits", "match_shape",
    ),
}
GUIDANCE_KEYS = {"opening", "right", "try_again", "reveal", "completed", "bye"}
ANIMAL_NAMES = {"cat": "小猫", "dog": "小狗", "bird": "小鸟", "fish": "小鱼"}
ANIMAL_PROMPTS = {art: f"【{name}叫声录音】听一听，是谁在叫？"
                  for art, name in ANIMAL_NAMES.items() if art != "fish"}

# Three individually approvable SD lessons for boot-time course selection.
# Short pack basenames are intentionally FAT-compatible and never reused.
UNIT_COURSES = {
    "shapes": ("preschool.math.shapes.v1", "preschool_shapes", 20011,
               "认识形状", "match_shape"),
    "counts": ("preschool.math.counts.v1", "preschool_counts", 20012,
               "数一数", "count"),
    "sizes": ("preschool.math.sizes.v1", "preschool_sizes", 20013,
              "比较大小", "big_small"),
}
SHAPES = ("circle", "square", "triangle", "star", "heart")
SHAPE_NAMES = {
    "circle": "圆形", "square": "正方形", "triangle": "三角形",
    "star": "星星", "heart": "爱心"
}
NUMBERS = {1: "一个", 2: "两个", 3: "三个", 4: "四个", 5: "五个"}
BLOCK_LABELS = {n: count.removesuffix("个") + "块积木" for n, count in NUMBERS.items()}
PICTURE_COUNT_PROMPTS = {
    "blocks": "数一数积木，选出一样多的圆点。",
    "dots": "数一数圆点，选出一样多的积木。",
}
BALL_NAMES = {"ball_big": "大球", "ball_small": "小球"}
KIND_SKILL = {"match_shape": "math.shapes_basic",
              "count": "math.count_1_5",
              "big_small": "math.size_compare", "animal_sound": "science.animal_sounds"}
MAX_LESSON_ROUNDS = game_pack.MAX_ROUNDS


def _option(art: str) -> dict[str, str]:
    if art in SHAPE_NAMES:
        name = SHAPE_NAMES[art]
    elif art.startswith("dots") and art[4:].isdigit() and int(art[4:]) in NUMBERS:
        name = NUMBERS[int(art[4:])] + "圆点"
    elif art.startswith("blocks") and art[6:].isdigit() and int(art[6:]) in BLOCK_LABELS:
        name = BLOCK_LABELS[int(art[6:])]
    elif art in BALL_NAMES:
        name = BALL_NAMES[art]
    elif art in ANIMAL_NAMES:
        name = ANIMAL_NAMES[art]
    elif art in game_pack.SIZED_ART:
        shape, _ = art.rsplit("_", 1)
        # All sizes of a shape have the same label so playback cannot give away the answer.
        name = "这张" + SHAPE_NAMES[shape] + "卡"
    else:
        raise ContentError("unknown option picture: " + str(art))
    return {"art": art, "label": name}


def _validate_picture_count_round(item: dict, pictures: list[str], where: str) -> None:
    target = item["target"]
    question = item["question_art"]
    if question == "blocks" + target:
        answer_family, prompt = "dots", PICTURE_COUNT_PROMPTS["blocks"]
    elif question == "dots" + target:
        answer_family, prompt = "blocks", PICTURE_COUNT_PROMPTS["dots"]
    elif question == "listen":
        answer_family = item["answer"][:-1]
        if answer_family not in ("dots", "blocks"):
            raise ContentError(f"{where}: listening requires a count picture answer")
        label = _option(answer_family + target)["label"]
        prompt = f"听一听，找出{label}。"
    else:
        raise ContentError(f"{where}: question picture and target count disagree")
    allowed = {answer_family + str(n) for n in NUMBERS}
    if (not set(pictures) <= allowed or item["answer"] != answer_family + target
            or item["prompt"] != prompt):
        raise ContentError(f"{where}: counting prompt, pictures and answer disagree")


def original_math_lesson() -> dict[str, Any]:
    """15 exercises: 5 shapes, 5 numbers, 5 size-judgment variants."""
    rounds: list[dict] = []
    # Keep the correct answer at different positions; the board may shuffle
    # again on each session. No numerical labels are required for a 3yo child.
    for i, shape in enumerate(SHAPES):
        arts = [SHAPES[(i + 1) % 5], SHAPES[(i + 2) % 5]]
        arts.insert(i % 3, shape)
        rounds.append({
            "kind": "match_shape", "skill": "math.shapes_basic",
            "target": shape, "question_art": shape,
            "prompt": "找出和上面一样的形状。", "answer": shape,
            "options": [_option(a) for a in arts],
        })
    for n in range(1, 6):
        # Distractors are neighboring values where possible; never include
        # 0 or 6, which are not in firmware's built-in artwork.
        distractors = [m for m in range(1, 6) if m != n]
        distractors.sort(key=lambda m: (abs(m - n), m))
        arts = [f"dots{distractors[0]}", f"dots{distractors[1]}"]
        arts.insert(n % 3, f"dots{n}")
        rounds.append({
            "kind": "count", "skill": "math.count_1_5", "target": str(n),
            "question_art": f"blocks{n}",
            "prompt": "数一数积木，选出一样多的圆点。",
            "answer": f"dots{n}", "options": [_option(a) for a in arts],
        })
    comparisons = [
        ("big", "哪个球更大？"),
        ("small", "哪个球更小？"),
        ("big", "找出大球。"),
        ("small", "找出小球。"),
        ("big", "听一听，哪一个是大球？"),
    ]
    for i, (target, prompt) in enumerate(comparisons):
        # Answer is first for rounds 1 and 4 only, so position is not a cue.
        other = "ball_small" if target == "big" else "ball_big"
        arts = [f"ball_{target}", other] if i in (0, 3) else [other, f"ball_{target}"]
        rounds.append({
            "kind": "big_small", "skill": "math.size_compare",
            "target": target, "question_art": "listen",
            "prompt": prompt, "answer": f"ball_{target}",
            "options": [_option(a) for a in arts],
        })
    lesson = {
        "schema_version": SCHEMA,
        "lesson_uid": LESSON_UID,
        "game_id": "preschool_math",
        "content_id": LESSON_ID,
        "revision": 1,
        "title": "形状与数量",
        "locale": "zh-Hans",
        "age_band": "3-5",
        "source": {
            "origin": "original-preschool-exercises",
            "reference_url": "https://github.com/KDE/gcompris",
            "copied_assets": False,
            "notes": "Original prompts and art combinations; no copied QML/audio/images."
        },
        "review": {"status": "draft"},
        "rounds": rounds,
    }
    return validate_lesson(lesson)


def original_math_unit_lessons() -> dict[str, dict[str, Any]]:
    """Split the original 15 questions into three *separately reviewed* units.

    This only prepares draft GAMELESSON1 input; all three packs must go
    through real audio, adult approval, and the existing KPG1 build gate.
    """
    import copy
    base = original_math_lesson()
    results = {}
    for basename, (uid, game_id, content_id, title, kind) in UNIT_COURSES.items():
        unit = copy.deepcopy(base)
        unit.update({
            "lesson_uid": uid, "game_id": game_id,
            "content_id": content_id, "title": title,
            "rounds": [r for r in unit["rounds"] if r["kind"] == kind],
        })
        results[basename] = validate_lesson(unit)
    return results


def _text(value: Any, where: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(
            ord(ch) < 32 for ch in value):
        raise ContentError(f"{where}: invalid text")
    return value


def _validate_guidance(value: Any) -> None:
    if not isinstance(value, dict) or set(value) != GUIDANCE_KEYS:
        raise ContentError("lesson: guidance requires opening, right, try_again, reveal, completed, bye")
    for key, text in value.items():
        _text(text, f"guidance.{key}", 80)


def _validate_v10_round(item: dict, pictures: list[str], arts: list[dict],
                        v10_spec: tuple[str, str, int, str, str, str], where: str) -> None:
    _, _, _, _, expected_skill, expected_kind = v10_spec
    if item["kind"] != expected_kind or item["skill"] != expected_skill:
        raise ContentError(f"{where}: unsupported kind/skill for lesson")
    target = item["target"]
    question_art = item["question_art"]
    if expected_skill == "social.daily_habits":
        labels = [o["label"] for o in arts]
        if len(set(labels)) != len(labels) or any(len(lbl.strip()) < 2 or len(lbl) > 20 for lbl in labels):
            raise ContentError(f"{where}: habit option labels must be distinct 2..20 chars")
        if question_art not in game_pack.ART and question_art not in game_pack.QUESTION_ONLY_ART:
            raise ContentError(f"{where}: invalid habit question_art")
        if target != item["answer"]:
            raise ContentError(f"{where}: habit target and answer must match")
        return

    for o in arts:
        if o != _option(o["art"]):
            raise ContentError(f"{where}: wrong option label for artwork")

    if expected_skill == "math.shapes_basic":
        if target not in SHAPES or item["answer"] != target or not set(pictures) <= set(SHAPES):
            raise ContentError(f"{where}: incorrect shape question")
        if question_art not in (target, "listen"):
            raise ContentError(f"{where}: shape question_art mismatch")
        if question_art == "listen" and SHAPE_NAMES[target] not in item["prompt"]:
            raise ContentError(f"{where}: spoken shape prompt must name target shape")
    elif expected_skill == "math.size_compare":
        if question_art in SHAPES:
            sizes = ("small", "large") if len(pictures) == 2 else game_pack.SIZED_NAMES
            expected_pictures = {f"{question_art}_{size}" for size in sizes}
            expected_answer = f"{question_art}_{'large' if target == 'big' else 'small'}"
        elif question_art == "listen":
            expected_pictures = {"ball_big", "ball_small"}
            expected_answer = "ball_" + str(target)
        else:
            raise ContentError(f"{where}: incorrect big/small question")
        if target not in ("big", "small") or item["answer"] != expected_answer or \
                set(pictures) != expected_pictures:
            raise ContentError(f"{where}: incorrect big/small question")
        expected_target = "big" if ("大" in item["prompt"]) else "small"
        if ("大" in item["prompt"] and "小" in item["prompt"]) or \
                (not any(word in item["prompt"] for word in ("大", "小"))) or \
                target != expected_target:
            raise ContentError(f"{where}: size prompt/answer inconsistent")
    elif expected_skill == "math.count_1_5":
        if target not in ("1", "2", "3", "4", "5"):
            raise ContentError(f"{where}: incorrect counting question")
        if question_art == "blocks" + target:
            answer_family = "dots"
        elif question_art == "dots" + target:
            answer_family = "blocks"
        elif question_art == "listen":
            answer_family = item["answer"][:-1]
            if answer_family not in ("dots", "blocks"):
                raise ContentError(f"{where}: listening requires a count picture answer")
            if _option(answer_family + target)["label"] not in item["prompt"]:
                raise ContentError(f"{where}: listening count prompt and target disagree")
        else:
            raise ContentError(f"{where}: question picture and target count disagree")
        allowed = {answer_family + str(n) for n in NUMBERS}
        if not set(pictures) <= allowed or item["answer"] != answer_family + target:
            raise ContentError(f"{where}: counting pictures and answer disagree")
    elif expected_skill == "science.animal_habits":
        if target not in ANIMAL_NAMES or item["answer"] != target or \
                not set(pictures) <= set(ANIMAL_NAMES) or \
                question_art not in (target, "listen"):
            raise ContentError(f"{where}: animal habit question/answer mismatch")
    elif expected_skill == "math.more_less":
        if target not in ("1", "2", "3", "4", "5") or \
                not (isinstance(question_art, str) and question_art.startswith("blocks")
                     and question_art[6:] in ("1", "2", "3", "4", "5")):
            raise ContentError(f"{where}: block tower requires blocks1..5 question and 1..5 target")
        base = int(question_art[6:])
        has_more = "多" in item["prompt"]
        has_less = "少" in item["prompt"]
        if has_more == has_less:
            raise ContentError(f"{where}: block tower prompt must state 多 or 少 unambiguously")
        expected_num = base + (1 if has_more else -1)
        answer_family = item["answer"][:-1]
        if int(target) != expected_num or answer_family not in ("blocks", "dots") or \
                item["answer"] != f"{answer_family}{target}" or \
                not set(pictures) <= {f"{answer_family}{n}" for n in NUMBERS}:
            raise ContentError(f"{where}: block tower math answer mismatch")
    else:
        raise ContentError(f"{where}: unknown V10 lesson skill")


def validate_lesson(raw: Any) -> dict:
    required = {"schema_version", "lesson_uid", "game_id", "content_id",
                "revision", "title", "locale", "age_band", "source",
                "review", "rounds"}
    if not isinstance(raw, dict) or not required <= set(raw) <= required | {"guidance"}:
        raise ContentError("lesson: missing or unexpected field")
    if raw["schema_version"] != SCHEMA or raw["age_band"] != "3-5" or \
            raw["locale"] != "zh-Hans":
        raise ContentError("lesson: invalid schema/locale/age")
    identity = (raw["lesson_uid"], raw["game_id"],
                raw["content_id"], raw["title"])
    standard = (LESSON_UID, "preschool_math", LESSON_ID, "形状与数量")
    unit_identity = None
    for name, (uid, game_id, number, title, kind) in UNIT_COURSES.items():
        if raw["lesson_uid"] == uid:
            unit_identity = (uid, game_id, number, title, kind)
            break
    v10_spec = None
    for spec in V10_COURSES.values():
        if raw["lesson_uid"] == spec[0]:
            v10_spec = spec
            break
    if identity not in (standard, POST_OFFICE, ANIMAL_SOUNDS, PICTURE_COUNT) and (
            unit_identity is None or identity != unit_identity[:4]) and (
            v10_spec is None or identity != v10_spec[:4]):
        raise ContentError("lesson: unexpected identity")
    if "guidance" in raw:
        _validate_guidance(raw["guidance"])
    elif v10_spec is not None:
        raise ContentError("lesson: V10 course requires session guidance prompts")
    if type(raw["content_id"]) is not int or not 20000 <= raw["content_id"] < 40000:
        raise ContentError("lesson: content_id must be in 20000..39999")
    if type(raw["revision"]) is not int or not 1 <= raw["revision"] <= 0xFFFFFFFF:
        raise ContentError("lesson: revision invalid")
    _text(raw["title"], "title", 40)
    if raw["review"] != {"status": "draft"}:
        raise ContentError("lesson: auto-approval forbidden")
    source = raw["source"]
    fields = {"origin", "reference_url", "copied_assets", "notes"}
    animal_lesson = identity == ANIMAL_SOUNDS
    picture_count_lesson = identity == PICTURE_COUNT
    if animal_lesson:
        fields.add("recordings")
    if not isinstance(source, dict) or set(source) != fields:
        raise ContentError("lesson: provenance missing")
    if animal_lesson:
        recordings = source["recordings"]
        if source["origin"] != "real-animal-recordings" or \
                source["reference_url"] != "https://commons.wikimedia.org/" or \
                source["copied_assets"] is not True or not isinstance(recordings, dict) or \
                set(recordings) != set(ANIMAL_PROMPTS):
            raise ContentError("lesson: real animal recording provenance required")
        for recording in recordings.values():
            if not isinstance(recording, dict) or set(recording) != {
                    "url", "source_page", "sha256", "license", "author", "start_ms", "limit_ms"}:
                raise ContentError("lesson: invalid recording provenance")
            if not isinstance(recording["url"], str) or not isinstance(recording["source_page"], str) or \
                    not recording["url"].startswith("https://upload.wikimedia.org/wikipedia/commons/") or \
                    not recording["source_page"].startswith("https://commons.wikimedia.org/wiki/File:") or \
                    not isinstance(recording["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", recording["sha256"]) or \
                    recording["license"] not in ("CC0-1.0", "PD-self") or \
                    type(recording["start_ms"]) is not int or not 0 <= recording["start_ms"] <= 5000 or \
                    type(recording["limit_ms"]) is not int or not 100 <= recording["limit_ms"] <= 5000:
                raise ContentError("lesson: invalid recording URL, digest, license or duration")
            _text(recording["author"], "recording author", 100)
    elif v10_spec is not None:
        if source["origin"] != "original-preschool-exercises" or \
                source["reference_url"] not in (None, "https://github.com/KDE/gcompris") or \
                source["copied_assets"] is not False:
            raise ContentError("lesson: original content provenance required")
    elif source["origin"] != "original-preschool-exercises" or \
            source["reference_url"] != (None if picture_count_lesson else "https://github.com/KDE/gcompris") or \
            source["copied_assets"] is not False:
        raise ContentError("lesson: original content provenance required")
    _text(source["notes"], "source.notes", 300)
    rounds = raw["rounds"]
    if not isinstance(rounds, list) or not 1 <= len(rounds) <= MAX_LESSON_ROUNDS:
        raise ContentError("lesson: 1..64 rounds required")
    if v10_spec is not None and len(rounds) < 8:
        raise ContentError("lesson: V10 course requires at least 8 progressive rounds")
    if unit_identity and (len(rounds) != 5 or
                          any(r.get("kind") != unit_identity[4] for r in rounds
                              if isinstance(r, dict))):
        raise ContentError("lesson: unit course requires five rounds of its own skill")
    if picture_count_lesson and len(rounds) != 12:
        raise ContentError("lesson: picture counting requires twelve rounds")
    for n, item in enumerate(rounds, 1):
        where = f"round {n}"
        if not isinstance(item, dict) or set(item) != {
                "kind", "skill", "target", "question_art",
                "prompt", "answer", "options"}:
            raise ContentError(f"{where}: malformed")
        kind = item["kind"]
        _text(item["prompt"], f"{where} prompt", 100)
        arts = item["options"]
        if not isinstance(arts, list) or len(arts) not in (2, 3):
            raise ContentError(f"{where}: need 2-3 options")
        if any(not isinstance(o, dict) or set(o) != {"art", "label"} for o in arts):
            raise ContentError(f"{where}: invalid option fields")
        pictures = [o["art"] for o in arts]
        if len(set(pictures)) != len(pictures) or any(a not in game_pack.ART for a in pictures):
            raise ContentError(f"{where}: invalid/repeated artwork")
        for o in arts:
            _text(o["label"], f"{where} option label", 24)
        if item["answer"] not in pictures:
            raise ContentError(f"{where}: answer not among choices")
        if v10_spec is not None:
            _validate_v10_round(item, pictures, arts, v10_spec, where)
            continue
        if kind not in KIND_SKILL or item["skill"] != KIND_SKILL[kind]:
            raise ContentError(f"{where}: unsupported kind/skill")
        if (kind == "animal_sound") != animal_lesson:
            raise ContentError(f"{where}: animal recording questions require the animal lesson")
        if picture_count_lesson and kind != "count":
            raise ContentError(f"{where}: picture counting requires a count round")
        for o in arts:
            if o != _option(o["art"]):
                raise ContentError(f"{where}: wrong option label for artwork")
        target = item["target"]
        if kind == "animal_sound":
            if not isinstance(target, str) or target not in ANIMAL_PROMPTS or item["answer"] != target or \
                    item["question_art"] != "listen" or item["prompt"] != ANIMAL_PROMPTS[target] or \
                    not set(pictures) <= ANIMAL_NAMES.keys():
                raise ContentError(f"{where}: animal call, picture and answer do not match")
        elif kind == "match_shape":
            if target not in SHAPES or item["question_art"] != target or \
                    item["answer"] != target or not set(pictures) <= set(SHAPES):
                raise ContentError(f"{where}: incorrect shape question")
        elif kind == "count":
            if target not in ("1", "2", "3", "4", "5"):
                raise ContentError(f"{where}: incorrect counting question")
            if picture_count_lesson:
                _validate_picture_count_round(item, pictures, where)
                continue
            allowed_art = {"blocks" + target}
            if identity == POST_OFFICE:
                allowed_art.add("dots" + target)
            if item["question_art"] not in allowed_art or \
                    item["answer"] != "dots" + target or \
                    any(not a.startswith("dots") for a in pictures):
                raise ContentError(f"{where}: incorrect counting question")
        else:
            question_art = item["question_art"]
            if identity == POST_OFFICE and question_art in SHAPES:
                sizes = ("small", "large") if len(pictures) == 2 else game_pack.SIZED_NAMES
                expected_pictures = {f"{question_art}_{size}" for size in sizes}
                expected_answer = f"{question_art}_{'large' if target == 'big' else 'small'}"
            else:
                if question_art != "listen":
                    raise ContentError(f"{where}: incorrect big/small question")
                expected_pictures = {"ball_big", "ball_small"}
                expected_answer = "ball_" + str(target)
            if target not in ("big", "small") or item["answer"] != expected_answer or \
                    set(pictures) != expected_pictures:
                raise ContentError(f"{where}: incorrect big/small question")
            expected_target = "big" if ("大" in item["prompt"]) else "small"
            if ("大" in item["prompt"] and "小" in item["prompt"]) or \
                    (not any(word in item["prompt"] for word in ("大", "小"))) or \
                    target != expected_target:
                raise ContentError(f"{where}: size prompt/answer inconsistent")
    return raw


def audio_key(text: str) -> str:
    """Stable content-addressed audio slot ID, not a voice or audio fingerprint."""
    return "clip_" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


def audio_script(lesson: dict) -> dict:
    validate_lesson(lesson)
    clips: dict[str, str] = {}
    for r in lesson["rounds"]:
        for utterance in [r["prompt"]] + [o["label"] for o in r["options"]]:
            key = audio_key(utterance)
            if key in clips and clips[key] != utterance:
                raise ContentError("audio key collision")
            clips[key] = utterance
    return {"schema_version": 1, "locale": lesson["locale"],
            "clips": dict(sorted(clips.items()))}


def audio_map(lesson: dict) -> dict:
    script = audio_script(lesson)
    return {"schema_version": 1,
            "clips": {key: f"clips/{key}.wav" for key in script["clips"]}}
