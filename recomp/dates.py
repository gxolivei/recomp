from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from recomp import config

TZ = ZoneInfo(config.carregar()["fuso"])  # "today" is a local date: the install's time zone (data/config.json)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def today() -> str:
    """Current local date (the configured time zone), ISO format."""
    return _now_utc().astimezone(TZ).date().isoformat()


def now_iso() -> str:
    return _now_utc().astimezone(TZ).isoformat(timespec="seconds")


def shift(d: str, days: int) -> str:
    return (date.fromisoformat(d) + timedelta(days=days)).isoformat()


def monday(d: str) -> str:
    """Monday of the week of d. Weeks run Monday to Sunday."""
    return shift(d, -date.fromisoformat(d).weekday())


def span(ini: str, fim: str) -> list[str]:
    """Every date from ini to fim inclusive."""
    a, b = date.fromisoformat(ini), date.fromisoformat(fim)
    return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]
