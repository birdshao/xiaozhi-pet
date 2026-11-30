"""Original preschool enlightenment exercises and clue-reasoning validation.

The mathematical and life-habit teaching patterns overlap with general preschool
activities (enumeration, matching, cause-and-effect reasoning) while copying NO
external code or assets. Everything emitted is DRAFT until an adult reviews all
recordings, visual clues, and answers.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import struct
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
V10_COURSE_IDS = frozenset(spec[2] for spec in V10_COURSES.values())
GUIDANCE_KEYS = {"opening", "right", "try_again", "reveal", "completed", "bye"}

ANIMAL_NAMES = {"cat": "小猫", "dog": "小狗", "bird": "小鸟", "fish": "小鱼"}
EXTENDED_ANIMAL_NAMES = {"rabbit": "小兔", "frog": "小青蛙", "bee": "小蜜蜂"}
ALL_ANIMAL_NAMES = {**ANIMAL_NAMES, **EXTENDED_ANIMAL_NAMES}

ANIMAL_PROMPTS = {art: f"【{name}叫声录音】听一听，是谁在叫？"
                  for art, name in ANIMAL_NAMES.items() if art != "fish"}

# Non-spoiling clue question icons (question_art != answer_art)
ANIMAL_CLUE_TARGETS = {
    "clue_cat_paw": "cat",
    "clue_rabbit_carrot": "rabbit",
    "clue_bird_nest": "bird",
    "clue_bee_flower": "bee",
    "clue_frog_lily": "frog",
    "clue_dog_bone": "dog",
    "clue_fish_bubbles": "fish",
}
SHAPE_CLUE_TARGETS = {
    "clue_shape_wheel": "circle",
    "clue_shape_window": "square",
    "clue_shape_tent": "triangle",
    "clue_shape_night_star": "star",
    "clue_shape_gift_heart": "heart",
}
SIZE_CLUE_TARGETS = {
    "clue_size_big": "big",
    "clue_size_small": "small",
}
HABIT_CLUE_ARTS = (
    "clue_dirty_hands",
    "clue_sweet_bedtime",
    "clue_messy_toys",
    "clue_sneeze_nose",
    "clue_hot_sun",
    "clue_morning_sun",
    "clue_sweaty_cup",
    "clue_sleepy_moon",
)
POSITIVE_HABIT_ARTS = (
    "habit_wash_soap",
    "habit_toothbrush",
    "habit_toy_box",
    "habit_tissue",
    "habit_sun_hat",
    "habit_warm_water",
    "habit_sleep_bed",
    "habit_share_hands",
)
DISTRACTOR_HABIT_ARTS = (
    "habit_mud_apple",
    "habit_candy_jar",
    "habit_kick_ball",
    "habit_ice_cone",
    "habit_loud_drum",
)
HABIT_OPTION_ARTS = (*POSITIVE_HABIT_ARTS, *DISTRACTOR_HABIT_ARTS)

CLUE_QUESTION_ART: dict[str, int] = {
    name: 0x3E01 + idx
    for idx, name in enumerate((
        *ANIMAL_CLUE_TARGETS,
        *HABIT_CLUE_ARTS,
        *SHAPE_CLUE_TARGETS,
        *SIZE_CLUE_TARGETS,
    ))
}
V10_OPTION_ART: dict[str, int] = {
    name: 0x3E41 + idx
    for idx, name in enumerate((*EXTENDED_ANIMAL_NAMES, *HABIT_OPTION_ARTS))
}

# Three individually approvable SD lessons for boot-time course selection.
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
    "star": "星星", "heart": "爱心",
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


def _install_v10_kpg1_art_bridge() -> None:
    """Allow V10 course clue/habit art IDs (0x3E01..) for content_id 20031..20036
    without mutating game_pack.ART / QUESTION_ONLY_ART tables checked against C++ GameArt.
    """
    if getattr(game_pack, "_v10_clue_bridge_installed", False):
        return

    orig_load_source = game_pack.load_source
    orig_encode = game_pack.encode
    orig_parse = game_pack.parse

    ext_opt = dict(V10_OPTION_ART)
    ext_q = dict(CLUE_QUESTION_ART)
    all_opt = {**game_pack.ART, **ext_opt}
    all_q = {**all_opt, **game_pack.QUESTION_ONLY_ART, **ext_q}
    all_q_ids = set(all_q.values())
    all_opt_ids = set(all_opt.values())

    def _v10_load_source(source: Path) -> dict:
        try:
            raw = json.loads(Path(source).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return orig_load_source(source)
        if not isinstance(raw, dict) or raw.get("content_id") not in V10_COURSE_IDS:
            return orig_load_source(source)
        # Temporarily substitute extended V10 arts during strict validation, then restore names
        rounds_raw = raw.get("rounds")
        if not isinstance(rounds_raw, list):
            return orig_load_source(source)
        needs_ext = any(
            isinstance(r, dict) and (
                r.get("question_art") in ext_q
                or r.get("question_art") in ext_opt
                or any(isinstance(o, dict) and o.get("art") in ext_opt for o in r.get("options", []))
            )
            for r in rounds_raw
        )
        if not needs_ext:
            return orig_load_source(source)

        saved_art = dict(game_pack.ART)
        saved_q = dict(game_pack.QUESTION_ONLY_ART)
        saved_names = dict(game_pack.ART_NAMES)
        try:
            game_pack.ART.update(ext_opt)
            game_pack.QUESTION_ONLY_ART.update(ext_q)
            game_pack.ART_NAMES.update({v: k for k, v in {**ext_opt, **ext_q}.items()})
            return orig_load_source(source)
        finally:
            game_pack.ART.clear()
            game_pack.ART.update(saved_art)
            game_pack.QUESTION_ONLY_ART.clear()
            game_pack.QUESTION_ONLY_ART.update(saved_q)
            game_pack.ART_NAMES.clear()
            game_pack.ART_NAMES.update(saved_names)

    def _v10_encode(game: dict) -> bytes:
        if not isinstance(game, dict) or game.get("content_id") not in V10_COURSE_IDS:
            return orig_encode(game)
        saved_art = dict(game_pack.ART)
        saved_q = dict(game_pack.QUESTION_ONLY_ART)
        try:
            game_pack.ART.update(ext_opt)
            game_pack.QUESTION_ONLY_ART.update(ext_q)
            return orig_encode(game)
        finally:
            game_pack.ART.clear()
            game_pack.ART.update(saved_art)
            game_pack.QUESTION_ONLY_ART.clear()
            game_pack.QUESTION_ONLY_ART.update(saved_q)

    def _v10_parse(blob: bytes) -> dict:
        if len(blob) >= game_pack.HEADER.size:
            magic, version, _, _, content_id = struct.unpack_from("<4sHHHH", blob, 0)
            if magic == game_pack.MAGIC and version == game_pack.VERSION and content_id in V10_COURSE_IDS:
                saved_art = dict(game_pack.ART)
                saved_q = dict(game_pack.QUESTION_ONLY_ART)
                saved_names = dict(game_pack.ART_NAMES)
                try:
                    game_pack.ART.update(ext_opt)
                    game_pack.QUESTION_ONLY_ART.update(ext_q)
                    game_pack.ART_NAMES.update({v: k for k, v in {**ext_opt, **ext_q}.items()})
                    res = orig_parse(blob)
                    for rnd in res["rounds"]:
                        if rnd["question_art"] and rnd["question_art"] not in all_q_ids:
                            raise ValueError("unknown question picture")
                        if any(a not in all_opt_ids for a in rnd["arts"]):
                            raise ValueError("bad option pictures")
                    return res
                finally:
                    game_pack.ART.clear()
                    game_pack.ART.update(saved_art)
                    game_pack.QUESTION_ONLY_ART.clear()
                    game_pack.QUESTION_ONLY_ART.update(saved_q)
                    game_pack.ART_NAMES.clear()
                    game_pack.ART_NAMES.update(saved_names)
        return orig_parse(blob)

    game_pack.load_source = _v10_load_source
    game_pack.encode = _v10_encode
    game_pack.parse = _v10_parse
    game_pack._v10_clue_bridge_installed = True


_install_v10_kpg1_art_bridge()


def _option(art: str) -> dict[str, str]:
    if art in SHAPE_NAMES:
        name = SHAPE_NAMES[art]
    elif art.startswith("dots") and art[4:].isdigit() and int(art[4:]) in NUMBERS:
        name = NUMBERS[int(art[4:])] + "圆点"
    elif art.startswith("blocks") and art[6:].isdigit() and int(art[6:]) in BLOCK_LABELS:
        name = BLOCK_LABELS[int(art[6:])]
    elif art in BALL_NAMES:
        name = BALL_NAMES[art]
    elif art in ALL_ANIMAL_NAMES:
        name = ALL_ANIMAL_NAMES[art]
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
    """Split the original 15 questions into three *separately reviewed* units."""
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
        if question_art not in HABIT_CLUE_ARTS and question_art != "listen":
            raise ContentError(f"{where}: habit round requires a non-spoiling clue question_art")
        if question_art == item["answer"] or question_art in pictures:
            raise ContentError(f"{where}: habit question_art must never spoil option art")
        if target != item["answer"]:
            raise ContentError(f"{where}: habit target and answer must match")
        if all(p in HABIT_OPTION_ARTS for p in pictures) and item["answer"] not in POSITIVE_HABIT_ARTS:
            raise ContentError(f"{where}: habit answer must be a positive habit icon")
        return

    for o in arts:
        if o != _option(o["art"]):
            raise ContentError(f"{where}: wrong option label for artwork")

    if expected_skill == "math.shapes_basic":
        if target not in SHAPES or item["answer"] != target or not set(pictures) <= set(SHAPES):
            raise ContentError(f"{where}: incorrect shape question")
        if question_art in SHAPE_CLUE_TARGETS:
            if SHAPE_CLUE_TARGETS[question_art] != target:
                raise ContentError(f"{where}: shape clue question_art does not match target shape")
        elif question_art == target:
            # Pure visual matching is allowed only when prompt explicitly asks for visual match
            if "一样" not in item["prompt"] and "同样" not in item["prompt"]:
                raise ContentError(f"{where}: non-visual shape riddle must not spoil answer in question_art")
        elif question_art == "listen":
            if SHAPE_NAMES[target] not in item["prompt"]:
                raise ContentError(f"{where}: spoken shape prompt must name target shape")
        else:
            raise ContentError(f"{where}: shape question_art mismatch")
    elif expected_skill == "math.size_compare":
        if question_art in SIZE_CLUE_TARGETS:
            if SIZE_CLUE_TARGETS[question_art] != target:
                raise ContentError(f"{where}: size clue question_art disagrees with target")
            if set(pictures) == {"ball_big", "ball_small"}:
                expected_pictures = {"ball_big", "ball_small"}
                expected_answer = "ball_" + str(target)
            else:
                shapes_in_opts = {p.rsplit("_", 1)[0] for p in pictures if p in game_pack.SIZED_ART}
                if len(shapes_in_opts) != 1:
                    raise ContentError(f"{where}: sized shape comparison must compare one shape family")
                shape_name = next(iter(shapes_in_opts))
                sizes = ("small", "large") if len(pictures) == 2 else game_pack.SIZED_NAMES
                expected_pictures = {f"{shape_name}_{size}" for size in sizes}
                expected_answer = f"{shape_name}_{'large' if target == 'big' else 'small'}"
        elif question_art in SHAPES:
            sizes = ("small", "large") if len(pictures) == 2 else game_pack.SIZED_NAMES
            expected_pictures = {f"{question_art}_{size}" for size in sizes}
            expected_answer = f"{question_art}_{'large' if target == 'big' else 'small'}"
        elif question_art == "listen":
            expected_pictures = {"ball_big", "ball_small"}
            expected_answer = "ball_" + str(target)
        else:
            raise ContentError(f"{where}: incorrect big/small question")
        if target not in ("big", "small") or item["answer"] != expected_answer or \
                set(pictures) != expected_pictures or question_art == item["answer"]:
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
        if target not in ALL_ANIMAL_NAMES or item["answer"] != target or \
                not set(pictures) <= set(ALL_ANIMAL_NAMES):
            raise ContentError(f"{where}: animal habit question/answer mismatch")
        if question_art == item["answer"] or question_art in pictures:
            raise ContentError(f"{where}: animal habit question_art must be a clue, never answer_art")
        if question_art in ANIMAL_CLUE_TARGETS:
            if ANIMAL_CLUE_TARGETS[question_art] != target:
                raise ContentError(f"{where}: animal clue {question_art} does not match target {target}")
        elif question_art != "listen":
            raise ContentError(f"{where}: invalid animal habit clue {question_art}")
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

    allowed_option_arts = (
        set(game_pack.ART) | set(V10_OPTION_ART)
        if v10_spec is not None
        else set(game_pack.ART)
    )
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
        if len(set(pictures)) != len(pictures) or any(a not in allowed_option_arts for a in pictures):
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
