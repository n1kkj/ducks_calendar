from datetime import date

from celery import shared_task
from django.db import OperationalError
from django.utils import timezone

from ducks.telegram_api import TelegramClient, TelegramError

from .avatar import calendar_avatar
from .reminders import send_reminders
from .weekly import send_weekly_digest


@shared_task(bind=True, max_retries=5, ignore_result=True)
def deliver_reminders(self, scheduled_day: str | None = None) -> None:
    today = timezone.localdate()
    day = date.fromisoformat(scheduled_day) if scheduled_day else today
    if day != today:
        return
    try:
        send_reminders(TelegramClient.from_environment(), day)
    except (TelegramError, OperationalError) as error:
        raise self.retry(
            exc=error, kwargs={"scheduled_day": day.isoformat()}, countdown=120,
        ) from None


@shared_task(bind=True, max_retries=5, ignore_result=True)
def deliver_weekly_digest(self, scheduled_day: str | None = None) -> None:
    today = timezone.localdate()
    day = date.fromisoformat(scheduled_day) if scheduled_day else today
    if day != today or day.weekday() != 0:
        return
    try:
        send_weekly_digest(TelegramClient.from_environment(), day)
    except (TelegramError, OperationalError) as error:
        raise self.retry(
            exc=error, kwargs={"scheduled_day": day.isoformat()}, countdown=120,
        ) from None


@shared_task(autoretry_for=(TelegramError,), retry_backoff=120, max_retries=5, ignore_result=True)
def update_avatar() -> None:
    TelegramClient.from_environment().set_avatar(calendar_avatar(timezone.localdate()))
