"""Small, source-labelled weather boundary for the spoken wake flow."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import ssl
from typing import Any, Callable
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import certifi


OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_LOCATIONS: dict[str, tuple[float, float]] = {
    "Charlotte": (35.2271, -80.8431),
    "New York": (40.7128, -74.0060),
}

_WEATHER_CODES = {
    0: "晴朗",
    1: "大致晴朗",
    2: "局部多云",
    3: "阴天",
    45: "有雾",
    48: "有雾凇",
    51: "有小毛毛雨",
    53: "有毛毛雨",
    55: "有较强毛毛雨",
    56: "有冻毛毛雨",
    57: "有较强冻毛毛雨",
    61: "有小雨",
    63: "有雨",
    65: "有大雨",
    66: "有冻雨",
    67: "有较强冻雨",
    71: "有小雪",
    73: "有雪",
    75: "有大雪",
    77: "有冰粒",
    80: "有阵雨",
    81: "有较强阵雨",
    82: "有强阵雨",
    85: "有阵雪",
    86: "有强阵雪",
    95: "有雷暴",
    96: "有雷暴和小冰雹",
    99: "有强雷暴和冰雹",
}


class WeatherUnavailable(RuntimeError):
    """The external weather observation could not be verified."""


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _first_number(value: object) -> float | None:
    if not isinstance(value, list) or not value:
        return None
    return _number(value[0])


def _rounded(value: float | None) -> int | None:
    return int(round(value)) if value is not None else None


def _spoken_summary(
    *,
    city: str,
    temperature_f: int,
    apparent_f: int | None,
    condition: str,
    high_f: int | None,
    low_f: int | None,
    rain_probability: int | None,
) -> str:
    rows = [f"早上好。{city} 现在 {temperature_f} 华氏度，{condition}。"]
    if apparent_f is not None and apparent_f != temperature_f:
        rows.append(f"体感大约 {apparent_f} 度。")
    if high_f is not None and low_f is not None:
        rows.append(f"今天最高 {high_f} 度，最低 {low_f} 度。")
    if rain_probability is not None:
        rows.append(f"最高降水概率 {rain_probability}%。")
    return "".join(rows)


def fetch_current_weather(
    *,
    city: str,
    timezone_name: str,
    opener: Callable[..., Any] = urlopen,
    timeout_seconds: float = 10.0,
) -> dict[str, object]:
    """Fetch one current observation plus today's bounded forecast."""
    coordinates = WEATHER_LOCATIONS.get(city)
    if coordinates is None:
        raise WeatherUnavailable(f"unsupported weather city: {city}")
    latitude, longitude = coordinates
    query = urlencode({
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,apparent_temperature,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "temperature_unit": "fahrenheit",
        "timezone": timezone_name,
        "forecast_days": 1,
    })
    source_url = f"{OPEN_METEO_URL}?{query}"
    request = Request(source_url, headers={"User-Agent": "ShenzhouMorningWake/1.0"})
    context = ssl.create_default_context(cafile=certifi.where())
    try:
        with opener(request, timeout=timeout_seconds, context=context) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise WeatherUnavailable("Open-Meteo request failed") from exc
    if not isinstance(payload, dict):
        raise WeatherUnavailable("Open-Meteo returned an invalid payload")

    current = payload.get("current")
    daily = payload.get("daily")
    if not isinstance(current, dict) or not isinstance(daily, dict):
        raise WeatherUnavailable("Open-Meteo observation is incomplete")
    temperature = _rounded(_number(current.get("temperature_2m")))
    weather_code = _rounded(_number(current.get("weather_code")))
    if temperature is None or weather_code is None:
        raise WeatherUnavailable("Open-Meteo current observation is incomplete")

    apparent = _rounded(_number(current.get("apparent_temperature")))
    high = _rounded(_first_number(daily.get("temperature_2m_max")))
    low = _rounded(_first_number(daily.get("temperature_2m_min")))
    rain = _rounded(_first_number(daily.get("precipitation_probability_max")))
    condition = _WEATHER_CODES.get(weather_code, "天气状况暂未分类")
    observed_at = str(current.get("time") or "").strip() or datetime.now(timezone.utc).isoformat()

    return {
        "available": True,
        "provider": "Open-Meteo",
        "city": city,
        "timezone": timezone_name,
        "observed_at": observed_at,
        "temperature_f": temperature,
        "apparent_temperature_f": apparent,
        "condition": condition,
        "high_f": high,
        "low_f": low,
        "precipitation_probability": rain,
        "spoken_summary": _spoken_summary(
            city=city,
            temperature_f=temperature,
            apparent_f=apparent,
            condition=condition,
            high_f=high,
            low_f=low,
            rain_probability=rain,
        ),
        "source_url": source_url,
    }


__all__ = ["WEATHER_LOCATIONS", "WeatherUnavailable", "fetch_current_weather"]
