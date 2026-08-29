from __future__ import annotations

import json

import pytest

from neuralpal.proactive.weather import WeatherUnavailable, fetch_current_weather


class _Response:
    def __init__(self, payload: object) -> None:
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def test_weather_snapshot_is_source_labelled_and_spoken_without_invention() -> None:
    def opener(request, **_kwargs):
        assert "api.open-meteo.com" in request.full_url
        assert "temperature_unit=fahrenheit" in request.full_url
        return _Response({
            "current": {
                "time": "2026-08-30T06:45",
                "temperature_2m": 68.4,
                "apparent_temperature": 67.2,
                "weather_code": 2,
            },
            "daily": {
                "temperature_2m_max": [80.1],
                "temperature_2m_min": [62.3],
                "precipitation_probability_max": [20],
            },
        })

    result = fetch_current_weather(
        city="Charlotte",
        timezone_name="America/New_York",
        opener=opener,
    )

    assert result["available"] is True
    assert result["provider"] == "Open-Meteo"
    assert result["temperature_f"] == 68
    assert result["condition"] == "局部多云"
    assert result["spoken_summary"] == (
        "早上好。Charlotte 现在 68 华氏度，局部多云。体感大约 67 度。"
        "今天最高 80 度，最低 62 度。最高降水概率 20%。"
    )


def test_weather_rejects_an_unconfigured_city() -> None:
    with pytest.raises(WeatherUnavailable, match="unsupported weather city"):
        fetch_current_weather(city="Unknown", timezone_name="America/New_York")
