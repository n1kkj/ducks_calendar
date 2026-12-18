import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "ducks.settings")

app = Celery("ducks")
app.conf.update(
    broker_url=os.environ.get("CELERY_BROKER_URL", "redis://redis:6379/0"),
    broker_connection_retry_on_startup=True,
    timezone="Europe/Moscow",
    beat_schedule={
        "calendar-avatar": {
            "task": "calendar_app.tasks.update_avatar",
            "schedule": crontab(hour=0, minute=0),
            "options": {"expires": 86400},
        },
        "calendar-reminders-at-ten": {
            "task": "calendar_app.tasks.deliver_reminders",
            "schedule": crontab(hour=10, minute=0),
            "options": {"expires": 8 * 60 * 60},
        },
        "calendar-weekly-digest": {
            "task": "calendar_app.tasks.deliver_weekly_digest",
            "schedule": crontab(hour=10, minute=0, day_of_week="monday"),
            "options": {"expires": 8 * 60 * 60},
        },
    },
)
app.autodiscover_tasks()
