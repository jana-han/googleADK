"""Where and when the guest is ordering: time of day, weekday and weather.

The context is stored in session state under "context" before each turn, so
every agent and tool sees the same picture:

    {"local_time": "2026-12-19T12:30", "time": "12:30", "weekday": "Saturday",
     "period": "lunch", "greeting": "Good afternoon",
     "weather": {"temp_c": 9, "condition": "rain", "feel": "cold", "wet": True,
                 "summary": "9°C and rainy", "source": "live"}}

Live weather comes from Open-Meteo (free, no key) for the café's location,
set with CAFE_LATITUDE / CAFE_LONGITUDE. Set CAFE_WEATHER=off to skip it.
If the call fails, the weather is "unknown" and nothing depends on it.
"""

import os
import threading
import time
from datetime import datetime

import httpx

PERIODS = ["morning", "lunch", "afternoon", "evening"]

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_CACHE_SECONDS = 600

# Demo presets the page can switch between.
WEATHER_PRESETS = {
    "hot": {"temp_c": 31, "condition": "clear", "label": "Hot and sunny"},
    "mild": {"temp_c": 18, "condition": "cloudy", "label": "Mild and cloudy"},
    "rainy": {"temp_c": 9, "condition": "rain", "label": "Cold and rainy"},
    "cold": {"temp_c": 3, "condition": "clear", "label": "Cold and clear"},
}

CONDITION_WORDS = {
    "clear": "sunny",
    "cloudy": "cloudy",
    "fog": "foggy",
    "rain": "rainy",
    "snow": "snowing",
    "storm": "stormy",
}

HOT_AT_C = 24
COLD_AT_C = 12


def period_for(hour: int, minute: int = 0) -> str:
    t = hour * 60 + minute
    if 5 * 60 <= t < 11 * 60:
        return "morning"
    if 11 * 60 <= t < 15 * 60:
        return "lunch"
    if 15 * 60 <= t < 17 * 60 + 30:
        return "afternoon"
    return "evening"


def greeting_for(hour: int) -> str:
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    return "Good evening"


def condition_from_wmo(code: int) -> str:
    """Open-Meteo reports WMO weather codes."""
    if code == 0:
        return "clear"
    if code in (1, 2, 3):
        return "cloudy"
    if code in (45, 48):
        return "fog"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "storm"
    return "cloudy"


def describe_weather(temp_c: float, condition: str, source: str) -> dict:
    feel = "hot" if temp_c >= HOT_AT_C else "cold" if temp_c <= COLD_AT_C else "mild"
    words = CONDITION_WORDS.get(condition, condition)
    return {
        "temp_c": round(temp_c),
        "condition": condition,
        "feel": feel,
        "wet": condition in ("rain", "snow", "storm"),
        "summary": f"{round(temp_c)}°C and {words}",
        "source": source,
    }


UNKNOWN_WEATHER = {"source": "unknown", "summary": "", "feel": "", "wet": False}

_cache: dict = {}
_cache_lock = threading.Lock()


def fetch_live_weather(
    latitude: float | None = None, longitude: float | None = None, timeout: float = 3.0
) -> dict:
    """Current weather at the café, cached for ten minutes. Never raises."""
    if os.getenv("CAFE_WEATHER", "").lower() == "off":
        return dict(UNKNOWN_WEATHER)
    lat = latitude if latitude is not None else float(os.getenv("CAFE_LATITUDE", "51.5072"))
    lon = longitude if longitude is not None else float(os.getenv("CAFE_LONGITUDE", "-0.1276"))
    key = (round(lat, 2), round(lon, 2))
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < WEATHER_CACHE_SECONDS:
            return dict(hit[1])
    try:
        res = httpx.get(
            OPEN_METEO_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,apparent_temperature,weather_code",
            },
            timeout=timeout,
        )
        res.raise_for_status()
        current = res.json()["current"]
        weather = describe_weather(
            current.get("apparent_temperature", current["temperature_2m"]),
            condition_from_wmo(int(current["weather_code"])),
            source="live",
        )
    except Exception:
        weather = dict(UNKNOWN_WEATHER)
    with _cache_lock:
        _cache[key] = (time.monotonic(), weather)
    return dict(weather)


def preset_weather(name: str) -> dict | None:
    preset = WEATHER_PRESETS.get(name)
    if not preset:
        return None
    return describe_weather(preset["temp_c"], preset["condition"], source="preset")


def build_context(now: datetime, weather: dict | None = None) -> dict:
    return {
        "local_time": now.strftime("%Y-%m-%dT%H:%M"),
        "time": now.strftime("%H:%M"),
        "weekday": now.strftime("%A"),
        "period": period_for(now.hour, now.minute),
        "greeting": greeting_for(now.hour),
        "weather": weather or dict(UNKNOWN_WEATHER),
    }


def current_context() -> dict:
    """Server clock and live weather: used when nothing else set the context."""
    return build_context(datetime.now(), fetch_live_weather())
