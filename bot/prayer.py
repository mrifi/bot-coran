"""Horarios de rezo vía api.aladhan.com."""
import logging
from datetime import date, datetime, time, timedelta

import httpx

log = logging.getLogger(__name__)
URL = "https://api.aladhan.com/v1/timingsByCity/{d}"


def _parse(hhmm: str) -> time:
    h, m = hhmm.strip()[:5].split(":")
    return time(int(h), int(m))


async def fajr_time(day: date, city: str, country: str, method: int) -> time | None:
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(
                URL.format(d=day.strftime("%d-%m-%Y")),
                params={"city": city, "country": country, "method": method},
            )
            r.raise_for_status()
            return _parse(r.json()["data"]["timings"]["Fajr"])
    except Exception as e:  # red caída, ciudad mal escrita...
        log.warning("No pude obtener Fajr: %s", e)
        return None


def send_time(day: date, fajr: time | None, offset_min: int, fallback: str, tz) -> datetime:
    if fajr is None:
        return datetime.combine(day, _parse(fallback), tzinfo=tz)
    return datetime.combine(day, fajr, tzinfo=tz) + timedelta(minutes=offset_min)
