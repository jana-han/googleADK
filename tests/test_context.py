"""Time of day and weather."""

from datetime import datetime

import httpx
import pytest

from cafe_agent import context as c


@pytest.mark.parametrize(
    "hhmm, period",
    [("05:00", "morning"), ("10:59", "morning"), ("11:00", "lunch"), ("14:59", "lunch"),
     ("15:00", "afternoon"), ("17:29", "afternoon"), ("17:30", "evening"), ("02:00", "evening")],
)
def test_period_boundaries(hhmm, period):
    h, m = map(int, hhmm.split(":"))
    assert c.period_for(h, m) == period


def test_weather_codes_and_feel():
    assert c.condition_from_wmo(0) == "clear"
    assert c.condition_from_wmo(61) == "rain"
    assert c.condition_from_wmo(81) == "rain"
    assert c.condition_from_wmo(73) == "snow"
    hot = c.describe_weather(29.6, "clear", "live")
    assert hot["feel"] == "hot" and hot["summary"] == "30°C and sunny"
    wet = c.describe_weather(9, "rain", "live")
    assert wet["feel"] == "cold" and wet["wet"] and wet["summary"] == "9°C and rainy"


def test_build_context_with_a_preset():
    ctx = c.build_context(datetime(2026, 12, 19, 12, 30), c.preset_weather("rainy"))
    assert ctx["period"] == "lunch" and ctx["weekday"] == "Saturday"
    assert ctx["greeting"] == "Good afternoon" and ctx["weather"]["source"] == "preset"
    assert c.preset_weather("nope") is None


@pytest.fixture
def live_weather(monkeypatch):
    monkeypatch.setenv("CAFE_WEATHER", "on")
    c._cache.clear()
    yield
    c._cache.clear()


def test_live_weather_reads_open_meteo(monkeypatch, live_weather):
    calls = []

    def fake_get(url, params, timeout):
        calls.append(params)
        request = httpx.Request("GET", url)
        return httpx.Response(
            200,
            json={"current": {"temperature_2m": 8.4, "apparent_temperature": 6.1, "weather_code": 63}},
            request=request,
        )

    monkeypatch.setattr(c.httpx, "get", fake_get)
    weather = c.fetch_live_weather(51.5, -0.13)
    assert weather == {
        "temp_c": 6, "condition": "rain", "feel": "cold", "wet": True,
        "summary": "6°C and rainy", "source": "live",
    }
    c.fetch_live_weather(51.5, -0.13)  # cached
    assert len(calls) == 1


def test_live_weather_failure_is_unknown(monkeypatch, live_weather):
    def boom(*a, **k):
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(c.httpx, "get", boom)
    assert c.fetch_live_weather(1, 2)["source"] == "unknown"


def test_weather_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("CAFE_WEATHER", "off")
    assert c.fetch_live_weather()["source"] == "unknown"
