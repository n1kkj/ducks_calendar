import logging
from datetime import date, timedelta

from ducks.telegram_api import TelegramClient, TelegramError

from .models import AnnualEvent, DayPlan, Meeting, Member, MonthTask, ReminderDelivery, Vacation
from .recurrence import annual_date

logger = logging.getLogger(__name__)
NOTICE = {7: "Через неделю", 1: "Завтра", 0: "Сегодня"}


def send_once(client: TelegramClient, telegram_id: int, day: date, key: str, offset: int, text: str) -> None:
    delivery = {
        "telegram_id": telegram_id, "event_date": day,
        "event_key": key, "days_before": offset,
    }
    if ReminderDelivery.objects.filter(**delivery).exists():
        return
    try:
        client.send(telegram_id, text)
    except TelegramError as error:
        if error.status not in (400, 403):
            raise
        logger.warning("Участник %s недоступен для уведомлений в Telegram.", telegram_id)
    else:
        ReminderDelivery.objects.get_or_create(**delivery)


def scheduled_events(day: date) -> list:
    events = [
        (f"plan:{item.pk}", " · ".join(filter(None, (
            item.title, item.time.strftime("%H:%M") if item.time else "", item.place,
        ))))
        for item in DayPlan.objects.filter(date=day, done=False).order_by("time", "id")
    ]
    events.extend(
        (f"vacation:{item.pk}", f"Начало отпуска · {item.member.name}")
        for item in Vacation.objects.filter(start=day).select_related("member")
    )
    events.extend(
        (f"meeting:{item.pk}", f"Встреча · {item.label}")
        for item in Meeting.objects.filter(date=day)
    )
    events.extend(
        (f"task:{item.pk}", f"Задача месяца · {item.title}")
        for item in MonthTask.objects.filter(month=day, done=False)
    )
    birthday_names = set()
    for item in Member.objects.filter(active=True, birthday__month=day.month):
        if annual_date(item.birthday.month, item.birthday.day, day.year) == day:
            birthday_names.add(item.name)
            events.append((f"member:{item.pk}", f"День рождения · {item.name}"))
    for item in AnnualEvent.objects.filter(month=day.month):
        if annual_date(item.month, item.day, day.year) != day:
            continue
        if item.kind == AnnualEvent.Kind.BIRTHDAY:
            if item.name not in birthday_names:
                birthday_names.add(item.name)
                events.append((f"annual:{item.pk}", f"День рождения · {item.name}"))
        else:
            events.append((f"annual:{item.pk}", item.name))
    return events


def send_reminders(client: TelegramClient, today: date) -> None:
    recipients = list(Member.objects.filter(active=True).values_list("telegram_id", flat=True))
    for days_before, label in NOTICE.items():
        day = today + timedelta(days=days_before)
        for key, title in scheduled_events(day):
            for telegram_id in recipients:
                send_once(client, telegram_id, day, key, days_before, f"{label} · {day:%d.%m.%Y}\n{title}")
