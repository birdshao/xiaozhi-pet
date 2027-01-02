"""V31 Phase 2: On-Demand Camera Treasure Hunt & Bilingual Object Flashcards.

Picks kid-friendly household challenges biased toward weak English mastery
words or recent memories, keeps active challenges in a bounded RAM store (15 min
TTL), and verifies a single on-demand photo via Gemini multimodal vision with
strict JSON output and child-safe Mandarin replies.
"""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone as dt_timezone
import json
import logging
import random
import re
import threading
import time
from typing import Any, Callable
import uuid

from . import chat_rules

log = logging.getLogger("pet_learning.treasure_hunt")

CHALLENGE_TTL_S = 900.0
MAX_ACTIVE_CHALLENGES = 64
MAX_PHOTO_BYTES = int(1.5 * 1024 * 1024)
_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)

CURATED_CHALLENGES: tuple[dict[str, str], ...] = (
    {"target_cn": "红色的东西", "target_en": "red", "prompt_spoken": "团团想看一件红色的东西！快去客厅找找，拿到镜头前拍给我看吧！", "hint": "可以是苹果、玩具或者红书本"},
    {"target_cn": "蓝色的东西", "target_en": "blue", "prompt_spoken": "帮团团找一件蓝色的宝贝吧！Blue就是蓝色哦！", "hint": "找找蓝色水杯、积木或衣服"},
    {"target_cn": "黄色的东西", "target_en": "yellow", "prompt_spoken": "哇，我们来找一件亮晶晶的黄色东西吧！Yellow！", "hint": "香蕉、小鸭子或者黄色绘本都可以"},
    {"target_cn": "绿色的东西", "target_en": "green", "prompt_spoken": "去找一件像小草一样的绿色东西吧！Green！", "hint": "植物叶子、绿色玩具或积木"},
    {"target_cn": "水杯", "target_en": "cup", "prompt_spoken": "团团口渴啦，快帮我找一个cup水杯拍给我看吧！", "hint": "喝水的小杯子或保温杯"},
    {"target_cn": "苹果", "target_en": "apple", "prompt_spoken": "你能找到一个甜甜的apple苹果吗？找不到水果也可以找画着苹果的东西哦！", "hint": "真苹果或绘本里的苹果"},
    {"target_cn": "小勺子", "target_en": "spoon", "prompt_spoken": "猜猜看，吃饭用的spoon小勺子在哪里呀？", "hint": "宝宝的小勺子或饭勺"},
    {"target_cn": "绘本或书", "target_en": "book", "prompt_spoken": "团团想看一本你喜欢的book小书，拿来给团团看看封面吧！", "hint": "任意一本绘本或故事书"},
    {"target_cn": "毛绒玩具", "target_en": "toy", "prompt_spoken": "抱一只你最喜欢的toy小玩具来跟团团打招呼吧！", "hint": "小熊、玩偶或积木车"},
    {"target_cn": "圆形的东西", "target_en": "circle", "prompt_spoken": "睁大眼睛找一找，家里哪有圆圆的circle圆形东西呀？", "hint": "碗、盘子、球或瓶盖"},
    {"target_cn": "小鞋子", "target_en": "shoe", "prompt_spoken": "去找一只你的小shoe鞋子，拿到镜头前拍一下吧！", "hint": "拖鞋、运动鞋都可以"},
    {"target_cn": "积木或乐高", "target_en": "block", "prompt_spoken": "拿一块好玩的block积木给团团看是什么颜色吧！", "hint": "乐高或木头积木"},
    {"target_cn": "水瓶", "target_en": "bottle", "prompt_spoken": "帮团团找一个bottle小瓶子拍给我看吧！", "hint": "水壶或饮料瓶"},
    {"target_cn": "小枕头", "target_en": "pillow", "prompt_spoken": "软绵绵的pillow小枕头在哪里呀？快去抱过来拍一下！", "hint": "沙发靠垫或小枕头"},
    {"target_cn": "小碗", "target_en": "bowl", "prompt_spoken": "吃饭香香的bowl小碗在哪里呢？记得小心拿稳哦！", "hint": "塑料小碗或绘本里的碗"},
    {"target_cn": "牙刷", "target_en": "toothbrush", "prompt_spoken": "保护牙齿的好朋友toothbrush小牙刷在哪里呀？", "hint": "宝宝的牙刷或牙杯"},
)


def _today_ymd(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, dt_timezone(timedelta(hours=8))).strftime("%Y-%m-%d")


def _clean_line(raw: str, fallback: str, max_chars: int = 80) -> str:
    txt = str(raw or "").strip()[:max_chars]
    if not txt:
        return fallback
    cleaned, _ = chat_rules.check_output(txt, truncated=False)
    return cleaned or fallback


class TreasureHuntEngine:
    """Thread-safe RAM-backed household treasure hunt challenge engine."""

    def __init__(
        self,
        hub: Any,
        memory_store: Any,
        router_getter: Callable[[], Any],
        chat_provider_getter: Callable[[], Any] | None = None,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.hub = hub
        self.memory_store = memory_store
        self._router_getter = router_getter
        self._chat_provider_getter = chat_provider_getter
        self._clock = clock
        self._lock = threading.Lock()
        self._challenges: dict[str, dict[str, Any]] = {}

    def _router(self) -> Any:
        try:
            return self._router_getter()
        except Exception:  # noqa: BLE001
            return None

    def _prune(self, now_s: float) -> None:
        expired = [k for k, v in self._challenges.items() if now_s - v["created_at"] > CHALLENGE_TTL_S]
        for k in expired:
            self._challenges.pop(k, None)
        while len(self._challenges) > MAX_ACTIVE_CHALLENGES:
            oldest = min(self._challenges, key=lambda k: self._challenges[k]["created_at"])
            self._challenges.pop(oldest, None)

    def _pick_challenge(self, exclude_en: str = "") -> dict[str, str]:
        # Prefer weak English mastery words that exist in our curated bank.
        weak_words: set[str] = set()
        if self.hub is not None:
            try:
                rows = self.hub.list_mastery(domain="english")
                for r in rows:
                    if int(r.get("mastery_score") or 0) < 75:
                        weak_words.add(str(r.get("card_id") or "").strip().lower())
            except Exception:  # noqa: BLE001
                pass
        pool = [c for c in CURATED_CHALLENGES if c["target_en"] != exclude_en] or list(CURATED_CHALLENGES)
        biased = [c for c in pool if c["target_en"] in weak_words]
        return dict(random.choice(biased if biased else pool))

    def start_challenge(
        self,
        terminal_id: str,
        *,
        mode: str = "mixed",
        child_name: str = "",
        exclude_en: str = "",
    ) -> dict[str, Any]:
        now_s = float(self._clock())
        chosen = self._pick_challenge(exclude_en=exclude_en.strip().lower())
        cid = f"th_{uuid.uuid4().hex[:10]}"
        entry = {
            "challenge_id": cid,
            "target_cn": chosen["target_cn"],
            "target_en": chosen["target_en"],
            "prompt_spoken": chosen["prompt_spoken"],
            "hint": chosen["hint"],
            "mode": (mode or "mixed")[:16],
            "terminal_id": (terminal_id or "tv-aris780d")[:40],
            "solved": False,
            "created_at": now_s,
        }
        with self._lock:
            self._prune(now_s)
            self._challenges[cid] = entry
        return {
            "ok": True,
            "challenge_id": cid,
            "target_cn": entry["target_cn"],
            "target_en": entry["target_en"],
            "prompt_spoken": entry["prompt_spoken"],
            "hint": entry["hint"],
            "mode": entry["mode"],
        }

    def _call_vision_json(
        self,
        target_cn: str,
        target_en: str,
        image_bytes: bytes,
        mime_type: str,
    ) -> dict[str, Any] | None:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        sys_prompt = (
            "你是陪3到6岁小朋友玩室内实物寻宝游戏的小橘猫团团。"
            "请仔细看照片，判断是否包含或接近目标物品。对小朋友要宽容鼓励，哪怕是绘本图画、玩具或部分入镜也算找到。"
            "只输出严格JSON（不要解释或代码块）："
            '{"matched":true,"detected_item":"识别到的东西简短中文","praise_spoken":"1到2句温柔夸奖或引导重试，不超过55字",'
            '"english_tip":"一句超短双语小词句，如 Cup, 水杯！","bonus_fact":"一句有趣的小科普，不超过35字"}。'
        )
        usr = f"当前寻宝目标：{target_cn}（英文：{target_en}）。请判断照片里找到了吗？"
        router = self._router()
        if router is not None and getattr(router, "configured", False) and router.try_consume("agent"):
            payload = {
                "contents": [{"parts": [
                    {"inlineData": {"mimeType": mime_type, "data": b64}},
                    {"text": usr},
                ]}],
                "systemInstruction": {"parts": [{"text": sys_prompt}]},
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3},
            }
            data = router._post_model(router.fast_model, "generateContent", payload, 18.0)
            if isinstance(data, dict):
                raw_parts = []
                for c in (data.get("candidates") or [])[:1]:
                    for pt in (c.get("content") or {}).get("parts") or []:
                        if isinstance(pt.get("text"), str):
                            raw_parts.append(pt["text"])
                raw = "".join(raw_parts).strip()
                m = _CODE_FENCE_RE.fullmatch(raw)
                if m:
                    raw = m.group(1).strip()
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        return parsed
                except ValueError:
                    pass

        # Fallback to legacy chat_provider.complete_vision when router isn't configured (e.g. unit tests)
        if self._chat_provider_getter is not None:
            try:
                provider = self._chat_provider_getter()
                vfn = getattr(provider, "complete_vision", None)
                if provider is not None and getattr(provider, "configured", False) and callable(vfn):
                    reply = vfn(sys_prompt, usr, b64, mime_type=mime_type)
                    raw = str(getattr(reply, "text", "") or "").strip()
                    m = _CODE_FENCE_RE.fullmatch(raw)
                    if m:
                        raw = m.group(1).strip()
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict):
                        return parsed
            except Exception as err:  # noqa: BLE001
                log.warning("treasure_vision_fallback error=%s", type(err).__name__)
        return None

    def verify_photo(
        self,
        challenge_id: str,
        image_bytes: bytes,
        mime_type: str = "image/jpeg",
        terminal_id: str = "tv-aris780d",
    ) -> dict[str, Any]:
        if not image_bytes or len(image_bytes) > MAX_PHOTO_BYTES:
            raise ValueError("INVALID_IMAGE_SIZE")
        now_s = float(self._clock())
        with self._lock:
            self._prune(now_s)
            entry = self._challenges.get(str(challenge_id or "").strip())
        if entry is None:
            raise KeyError("CHALLENGE_NOT_FOUND")

        target_cn = entry["target_cn"]
        target_en = entry["target_en"]
        parsed = self._call_vision_json(target_cn, target_en, image_bytes, mime_type)

        if parsed is None:
            return {
                "ok": True,
                "challenge_id": entry["challenge_id"],
                "matched": False,
                "detected_item": "",
                "praise_spoken": f"团团刚刚没看清，我们把{target_cn}拿近一点再拍一次吧！",
                "english_tip": f"{target_en.capitalize()}, {target_cn}!",
                "bonus_fact": "慢慢对准镜头，团团马上帮你认出来！",
                "stars_awarded": 0,
                "gallery_id": "",
                "source": "fallback",
            }

        matched = bool(parsed.get("matched"))
        detected = str(parsed.get("detected_item") or target_cn)[:24]
        praise = _clean_line(
            str(parsed.get("praise_spoken") or ""),
            (f"哇，找到{target_cn}啦，小宝贝真厉害！" if matched else f"好像不是{target_cn}呢，我们再找找看吧！"),
            75,
        )
        en_tip = _clean_line(
            str(parsed.get("english_tip") or ""),
            f"{target_en.capitalize()}, {target_cn}!",
            48,
        )
        bonus = _clean_line(
            str(parsed.get("bonus_fact") or ""),
            "你观察得真仔细呀！",
            55,
        )

        stars = 0
        gallery_id = ""
        if matched and not entry["solved"]:
            entry["solved"] = True
            stars = 3
            if self.hub is not None:
                try:
                    self.hub.apply_event(
                        terminal_id[:40],
                        f"th-{entry['challenge_id']}",
                        "GAME_DONE",
                        {"name": f"实物寻宝:{target_cn}", "stars": stars},
                    )
                except Exception as err:  # noqa: BLE001
                    log.warning("treasure_event error=%s", type(err).__name__)
                try:
                    today = _today_ymd(now_s)
                    existing = {
                        str(r.get("card_id")): r
                        for r in self.hub.list_mastery(domain="english")
                    }
                    prev = existing.get(target_en) or {}
                    prev_score = int(prev.get("mastery_score") or 20)
                    self.hub.upsert_mastery([{
                        "card_id": target_en,
                        "domain": "english",
                        "theme": "treasure",
                        "seen_count": int(prev.get("seen_count") or 0) + 1,
                        "quiz_hits": int(prev.get("quiz_hits") or 0) + 1,
                        "quiz_misses": int(prev.get("quiz_misses") or 0),
                        "mastery_score": min(100, prev_score + 15),
                        "last_seen_date": today,
                        "next_review_date": today,
                    }])
                except Exception as err:  # noqa: BLE001
                    log.warning("treasure_mastery error=%s", type(err).__name__)
                try:
                    saved = self.hub.save_gallery_item(
                        terminal_id[:40],
                        f"寻宝：{target_cn}",
                        praise,
                        image_bytes,
                        mime_type,
                    )
                    gallery_id = str(saved.get("item_id") or "")
                except Exception as err:  # noqa: BLE001
                    log.warning("treasure_gallery error=%s", type(err).__name__)
            if self.memory_store is not None:
                self.memory_store.record_episode_async(
                    terminal_id[:40],
                    "treasure",
                    f"实物寻宝找到了{target_cn}（{target_en}）：{detected}",
                )

        return {
            "ok": True,
            "challenge_id": entry["challenge_id"],
            "matched": matched,
            "detected_item": detected,
            "praise_spoken": praise,
            "english_tip": en_tip,
            "bonus_fact": bonus,
            "stars_awarded": stars,
            "gallery_id": gallery_id,
            "source": "gemini_vision",
        }
