from datetime import date

# ТК РФ, ст. 112. Переносы для 2026 года перечислены в README.
RU_HOLIDAYS = {
    **{(1, day): "Новогодние каникулы" for day in (1, 2, 3, 4, 5, 6, 8)},
    (1, 7): "Рождество Христово",
    (2, 23): "День защитника Отечества",
    (3, 8): "Международный женский день",
    (5, 1): "Праздник Весны и Труда",
    (5, 9): "День Победы",
    (6, 12): "День России",
    (11, 4): "День народного единства",
}
RU_2026_TRANSFERS = {
    (1, 9): "Выходной перенесён с 3 января",
    (3, 9): "Выходной за 8 марта",
    (5, 11): "Выходной за 9 мая",
    (12, 31): "Выходной перенесён с 4 января",
}
PRODUCTION_CALENDARS = {("RU", 2026): (RU_HOLIDAYS, RU_2026_TRANSFERS)}


def production_day(day: date, country: str, year: int) -> dict | None:
    calendar = PRODUCTION_CALENDARS.get((country, year))
    if day.year != year or calendar is None:
        return None
    holidays, transfers = calendar
    key = day.month, day.day
    if key in holidays:
        return {"kind": "holiday", "label": holidays[key]}
    if key in transfers:
        return {"kind": "transfer", "label": transfers[key]}
    if day.weekday() >= 5:
        return {"kind": "weekend", "label": "Выходной"}
    return None
