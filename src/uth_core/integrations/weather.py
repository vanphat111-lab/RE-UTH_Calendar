import asyncio
from math import isfinite
from time import monotonic

import httpx
import structlog

from uth_core.modules.schedule import Weather

COORDINATES = {"CS1": "10.8023,106.7147", "CS2": "10.7934,106.7320", "CS3": "10.8524,106.6361"}


def _parse(response: httpx.Response) -> dict[str, Weather]:
    result = {}
    for day in response.json()["forecast"]["forecastday"]:
        for hour in day["hour"]:
            description = hour["condition"]["text"]
            temperature = hour["temp_c"]
            if (
                not isinstance(description, str)
                or type(temperature) not in (float, int)
                or not isfinite(temperature)
            ):
                continue
            text = description.casefold()
            icon = (
                "🌧️" if "mưa" in text else "⛈️" if "dông" in text else "☁️" if "mây" in text else "☀️"
            )
            result[hour["time"]] = Weather(temperature, description, icon)
    return result


class WeatherApi:
    def __init__(self, http: httpx.AsyncClient, key: str | None) -> None:
        self.http = http
        self.key = key
        self.cache: dict[str, tuple[float, dict[str, Weather]]] = {}
        self.locks = {c: asyncio.Lock() for c in COORDINATES}

    async def hourly(self, campus: str, *, refresh: bool = False) -> dict[str, Weather]:
        if not self.key or campus not in COORDINATES:
            return {}
        log = structlog.get_logger().bind(campus=campus)
        async with self.locks[campus]:
            cached = self.cache.get(campus)
            if not refresh and cached and cached[0] > monotonic():
                log.info("weather.cache.hit")
                return cached[1]
            start = monotonic()
            try:
                async with asyncio.timeout(3):
                    response = await self.http.get(
                        "https://api.weatherapi.com/v1/forecast.json",
                        params={"key": self.key, "q": COORDINATES[campus], "days": 2, "lang": "vi"},
                    )
                    log = log.bind(upstream_status=response.status_code)
                    response.raise_for_status()
                    forecast = _parse(response)
            except (
                TimeoutError,
                httpx.HTTPError,
                TypeError,
                ValueError,
                KeyError,
                OverflowError,
            ) as exc:
                log.warning(
                    "weather.request.failed",
                    error_type=type(exc).__name__,
                    duration_ms=round((monotonic() - start) * 1000),
                )
                forecast = {}
            else:
                log.info(
                    "weather.request.completed", duration_ms=round((monotonic() - start) * 1000)
                )
            if not forecast and cached and cached[0] > monotonic() and cached[1]:
                return {}
            self.cache[campus] = (monotonic() + (3600 if forecast else 60), forecast)
            return forecast
