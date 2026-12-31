"""Free, key-less live weather lookup for child voice turns (Open-Meteo).

No child utterance text ever leaves the box: the request sends only the
parent-configured fixed coordinates (default Shanghai) and caches the result
in memory for 15 minutes so repeat questions answer in < 5 ms.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

import httpx

log = logging.getLogger("pet_learning.weather")

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
CACHE_TTL_S = 900.0
STALE_TTL_S = 7200.0
TIMEOUT_S = 5.0
REFRESH_COOLDOWN_S = 60.0

_SUN_CODES = frozenset({0, 1})
_SNOW_CODES = frozenset({71, 73, 75, 77, 85, 86})
_RAIN_CODES = frozenset({51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99})

_WMO_LABELS: dict[int, tuple[str, bool]] = {
    0: ("晴天", False),
    1: ("大部晴朗", False),
    2: ("多云", False),
    3: ("阴天", False),
    45: ("有雾", False),
    48: ("有霜雾", False),
    51: ("有毛毛雨", True),
    53: ("有小雨", True),
    55: ("有中雨", True),
    56: ("有冻毛毛雨", True),
    57: ("有冻雨", True),
    61: ("有小雨", True),
    63: ("有中雨", True),
    65: ("有大雨", True),
    66: ("有冻雨", True),
    67: ("有大冻雨", True),
    71: ("有小雪", False),
    73: ("有中雪", False),
    75: ("有大雪", False),
    77: ("有雪粒", False),
    80: ("有小阵雨", True),
    81: ("有阵雨", True),
    82: ("有强阵雨", True),
    85: ("有小阵雪", False),
    86: ("有大阵雪", False),
    95: ("有雷阵雨", True),
    96: ("有雷雨夹冰雹", True),
    99: ("有强雷阵雨", True),
}


def describe_wmo(code: Any) -> tuple[str, bool]:
    """Return (Chinese description, rainy) for a WMO weather interpretation code."""
    try:
        key = int(code)
    except (TypeError, ValueError):
        return ("多云", False)
    return _WMO_LABELS.get(key, ("多云", False))


def _tip(rainy: bool, low_c: int, high_c: int) -> str:
    if rainy:
        return "出门记得带小雨伞哦。"
    if low_c <= 8:
        return "有点冷，记得穿暖和的外套哦。"
    if high_c >= 30:
        return "天气有点热，记得多喝温水哦。"
    if low_c <= 15:
        return "早晚有点凉，记得穿件小外套哦。"
    return "很适合出去玩哦。"


def format_weather(data: dict[str, Any], city: str, *, tomorrow: bool = False) -> str | None:
    """Turn an Open-Meteo JSON payload into one short child-friendly Chinese sentence."""
    daily = data.get("daily")
    if not isinstance(daily, dict):
        return None
    codes = daily.get("weather_code")
    highs = daily.get("temperature_2m_max")
    lows = daily.get("temperature_2m_min")
    idx = 1 if tomorrow else 0
    if not (isinstance(codes, list) and isinstance(highs, list) and isinstance(lows, list)):
        return None
    if len(codes) <= idx or len(highs) <= idx or len(lows) <= idx:
        return None
    try:
        high_c = round(float(highs[idx]))
        low_c = round(float(lows[idx]))
    except (TypeError, ValueError):
        return None
    prefix = f"{'明天' if tomorrow else '今天'}{city}"
    if not tomorrow:
        raw_current = data.get("current")
        current = raw_current if isinstance(raw_current, dict) else {}
        cur_code = current.get("weather_code", codes[0])
        desc, rainy = describe_wmo(cur_code)
        _, daily_rainy = describe_wmo(codes[0])
        rainy = rainy or daily_rainy
        cur_temp = current.get("temperature_2m")
        if cur_temp is not None:
            try:
                now_c = round(float(cur_temp))
                return f"{prefix}{desc}，现在{now_c}度，{low_c}到{high_c}度，{_tip(rainy, low_c, high_c)}"
            except (TypeError, ValueError):
                pass
        return f"{prefix}{desc}，{low_c}到{high_c}度，{_tip(rainy, low_c, high_c)}"
    desc, rainy = describe_wmo(codes[1])
    return f"{prefix}{desc}，{low_c}到{high_c}度，{_tip(rainy, low_c, high_c)}"


def badge_from_payload(data: dict[str, Any]) -> dict[str, int] | None:
    """Map an Open-Meteo payload to {icon: 1..5, temp_c: int} for the device badge.

    Icons: 1=sun, 2=cloud/fog, 3=rain/storm, 4=snow, 5=cold (<= 8C when not rainy/snowy).
    """
    if not isinstance(data, dict):
        return None
    raw_current = data.get("current")
    current = raw_current if isinstance(raw_current, dict) else {}
    raw_daily = data.get("daily")
    daily = raw_daily if isinstance(raw_daily, dict) else {}
    raw_codes = daily.get("weather_code")
    codes = raw_codes if isinstance(raw_codes, list) else []

    cur_temp = current.get("temperature_2m")
    temp_c: int | None = None
    if cur_temp is not None:
        try:
            temp_c = round(float(cur_temp))
        except (TypeError, ValueError):
            temp_c = None
    if temp_c is None:
        raw_highs = daily.get("temperature_2m_max")
        highs = raw_highs if isinstance(raw_highs, list) else []
        raw_lows = daily.get("temperature_2m_min")
        lows = raw_lows if isinstance(raw_lows, list) else []
        if highs and lows:
            try:
                temp_c = round((float(highs[0]) + float(lows[0])) / 2.0)
            except (TypeError, ValueError):
                temp_c = None
    if temp_c is None:
        return None

    raw_code = current.get("weather_code")
    if raw_code is None and codes:
        raw_code = codes[0]
    try:
        code = int(raw_code) if raw_code is not None else 2
    except (TypeError, ValueError):
        code = 2

    if code in _SNOW_CODES:
        icon = 4
    elif code in _RAIN_CODES:
        icon = 3
    elif temp_c <= 8:
        icon = 5
    elif code in _SUN_CODES:
        icon = 1
    else:
        icon = 2
    return {"icon": icon, "temp_c": int(temp_c)}


CACHE_MAX_LOCATIONS = 64


class OpenMeteoWeather:
    """Cached, fail-closed weather fetcher using fixed coordinates from Settings."""

    def __init__(self, settings, *, clock: Callable[[], float] = time.monotonic,
                 ttl: float = CACHE_TTL_S, transport: httpx.BaseTransport | None = None) -> None:
        self.city = getattr(settings, "weather_city", "上海") or "上海"
        self.lat = float(getattr(settings, "weather_lat", 31.23))
        self.lon = float(getattr(settings, "weather_lon", 121.47))
        self.timezone = getattr(settings, "timezone", "Asia/Shanghai") or "Asia/Shanghai"
        self._clock = clock
        self._ttl = ttl
        self._transport = transport
        self._lock = threading.Lock()
        self._cache: dict[tuple[str, float, float], tuple[float, float, dict[str, Any]]] = {}
        self._refreshing: set[tuple[str, float, float]] = set()
        self._last_refresh_at: dict[tuple[str, float, float], float] = {}

    def _resolve_location(
        self, city: str | None = None, lat: float | None = None, lon: float | None = None
    ) -> tuple[str, float, float, tuple[str, float, float]]:
        resolved_city = city.strip() if isinstance(city, str) and city.strip() else self.city
        resolved_lat = self.lat if lat is None else float(lat)
        resolved_lon = self.lon if lon is None else float(lon)
        key = (resolved_city, round(resolved_lat, 3), round(resolved_lon, 3))
        return resolved_city, resolved_lat, resolved_lon, key

    def _fetch(self, *, city: str | None = None, lat: float | None = None,
               lon: float | None = None) -> dict[str, Any] | None:
        _, resolved_lat, resolved_lon, key = self._resolve_location(city, lat, lon)
        now = self._clock()
        stale: dict[str, Any] | None = None
        with self._lock:
            entry = self._cache.get(key)
            if entry is not None:
                fresh_until, stale_until, cached_payload = entry
                if fresh_until > now:
                    return cached_payload
                if stale_until > now:
                    stale = cached_payload
        params = {
            "latitude": f"{resolved_lat:.4f}",
            "longitude": f"{resolved_lon:.4f}",
            "current": "temperature_2m,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min",
            "forecast_days": "2",
            "timezone": self.timezone,
        }
        try:
            with httpx.Client(timeout=TIMEOUT_S, follow_redirects=False,
                              trust_env=False, transport=self._transport) as client:
                resp = client.get(OPEN_METEO_URL, params=params)
                resp.raise_for_status()
                payload = resp.json()
        except Exception:  # noqa: BLE001 - network errors always fall back to fixed copy
            log.warning("weather_fetch_failed")
            return stale
        if not isinstance(payload, dict):
            return stale
        with self._lock:
            t_done = self._clock()
            if len(self._cache) >= CACHE_MAX_LOCATIONS and key not in self._cache:
                oldest = min(self._cache, key=lambda k: self._cache[k][0])
                del self._cache[oldest]
                self._last_refresh_at.pop(oldest, None)
            self._cache[key] = (t_done + self._ttl, t_done + STALE_TTL_S, payload)
        return payload

    def report(self, *, tomorrow: bool = False, city: str | None = None,
               lat: float | None = None, lon: float | None = None) -> str | None:
        resolved_city, resolved_lat, resolved_lon, _ = self._resolve_location(city, lat, lon)
        payload = self._fetch(city=resolved_city, lat=resolved_lat, lon=resolved_lon)
        if payload is None:
            return None
        return format_weather(payload, resolved_city, tomorrow=tomorrow)

    def cached_report(self, *, tomorrow: bool = False, city: str | None = None,
                      lat: float | None = None, lon: float | None = None) -> str | None:
        """Read-only RAM cache lookup (0 ms, never triggers network I/O)."""
        resolved_city, _, _, key = self._resolve_location(city, lat, lon)
        now = self._clock()
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            _, stale_until, payload = entry
            if stale_until <= now:
                return None
        return format_weather(payload, resolved_city, tomorrow=tomorrow)

    def _trigger_background_refresh(
        self, key: tuple[str, float, float], city: str, lat: float, lon: float, now: float
    ) -> None:
        with self._lock:
            if key in self._refreshing:
                return
            last_at = self._last_refresh_at.get(key)
            if last_at is not None and now - last_at < REFRESH_COOLDOWN_S:
                return
            self._refreshing.add(key)
            self._last_refresh_at[key] = now

        def _worker() -> None:
            try:
                self._fetch(city=city, lat=lat, lon=lon)
            finally:
                with self._lock:
                    self._refreshing.discard(key)

        threading.Thread(target=_worker, name="weather-refresh", daemon=True).start()

    def badge(self, *, city: str | None = None, lat: float | None = None,
              lon: float | None = None) -> dict[str, int] | None:
        """Return {icon: 1..5, temp_c: int} from RAM cache; triggers one async refresh if cold."""
        resolved_city, resolved_lat, resolved_lon, key = self._resolve_location(city, lat, lon)
        now = self._clock()
        payload: dict[str, Any] | None = None
        needs_refresh = False
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                needs_refresh = True
            else:
                fresh_until, stale_until, cached_payload = entry
                if fresh_until <= now:
                    needs_refresh = True
                if stale_until > now:
                    payload = cached_payload
        if needs_refresh:
            self._trigger_background_refresh(key, resolved_city, resolved_lat, resolved_lon, now)
        if payload is None:
            return None
        return badge_from_payload(payload)
