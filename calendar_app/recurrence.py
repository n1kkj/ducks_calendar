from calendar import monthrange
from datetime import date


def annual_date(month: int, day: int, year: int) -> date:
    return date(year, month, min(day, monthrange(year, month)[1]))
