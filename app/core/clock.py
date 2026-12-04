# app/core/clock.py — la hora de los cines. Los contenedores corren en UTC.
from datetime import date, datetime
from zoneinfo import ZoneInfo

CINEMA_ZONE = ZoneInfo("America/Bogota")


def cinema_now() -> datetime:
    return datetime.now(CINEMA_ZONE)


def cinema_today() -> date:
    return cinema_now().date()
