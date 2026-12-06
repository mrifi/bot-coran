"""Horarios de rezo vía api.aladhan.com."""
import logging
from datetime import date, datetime, time, timedelta

import httpx

log = logging.getLogger(__name__)
URL = "https://api.aladhan.com/v1/timingsByCity/{d}"


def _parse(hhmm: str) -> time:
    h, m = hhmm.strip()[:5].split(":")
    return time(int(h), int(m))


# Método de Aladhan según país (si no está, se usa PRAYER_METHOD)
METHODS = {"morocco": 21, "maroc": 21, "marruecos": 21, "france": 12, "francia": 12,
           "turkey": 13, "turquia": 13, "turquía": 13, "portugal": 22, "algeria": 19,
           "tunisia": 18, "egypt": 5, "saudi arabia": 4, "united arab emirates": 16}


def method_for(country: str, default: int) -> int:
    return METHODS.get(country.strip().lower(), default)


async def fajr_time(day: date, city: str, country: str, method: int) -> tuple[time | None, str | None]:
    """Devuelve (hora de Fajr, zona horaria IANA de la ciudad)."""
    try:
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.get(
                URL.format(d=day.strftime("%d-%m-%Y")),
                params={"city": city, "country": country, "method": method},
            )
            r.raise_for_status()
            data = r.json()["data"]
            return _parse(data["timings"]["Fajr"]), data.get("meta", {}).get("timezone")
    except Exception as e:  # red caída, ciudad mal escrita...
        log.warning("No pude obtener Fajr: %s", e)
        return None, None


def send_time(day: date, fajr: time | None, offset_min: int, fallback: str, tz) -> datetime:
    if fajr is None:
        return datetime.combine(day, _parse(fallback), tzinfo=tz)
    return datetime.combine(day, fajr, tzinfo=tz) + timedelta(minutes=offset_min)
