from datetime import date

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Member(models.Model):
    name = models.CharField("имя", max_length=120)
    telegram_id = models.PositiveBigIntegerField("Telegram ID", unique=True)
    active = models.BooleanField("доступ разрешён", default=True)
    birthday = models.DateField("дата рождения", blank=True, null=True)

    class Meta:
        ordering = ["name", "id"]
        verbose_name = "участник"
        verbose_name_plural = "участники"

    def __str__(self) -> str:
        return self.name


class AnnualEvent(models.Model):
    class Kind(models.TextChoices):
        BIRTHDAY = "birthday", "День рождения"
        ANNIVERSARY = "anniversary", "Годовщина"

    name = models.CharField("имя или название", max_length=120)
    kind = models.CharField("тип", max_length=11, choices=Kind.choices)
    month = models.PositiveSmallIntegerField("месяц", validators=[MinValueValidator(1), MaxValueValidator(12)])
    day = models.PositiveSmallIntegerField("день", validators=[MinValueValidator(1), MaxValueValidator(31)])

    class Meta:
        ordering = ["month", "day", "name"]
        verbose_name = "ежегодное событие"
        verbose_name_plural = "ежегодные события"
        constraints = [
            models.UniqueConstraint(fields=["month", "day", "kind", "name"], name="unique_annual_event"),
        ]

    def clean(self) -> None:
        if self.month is not None and self.day is not None:
            try:
                date(2000, self.month, self.day)
            except ValueError:
                raise ValidationError({"day": "Укажите существующую дату."}) from None

    def __str__(self) -> str:
        return self.name


class Vacation(models.Model):
    member = models.ForeignKey(Member, models.PROTECT, verbose_name="участник")
    start = models.DateField("начало")
    end = models.DateField("конец")
    note = models.CharField("комментарий", max_length=200, blank=True)

    class Meta:
        ordering = ["start", "id"]
        verbose_name = "отпуск"
        verbose_name_plural = "отпуска"
        constraints = [
            models.CheckConstraint(check=Q(end__gte=F("start")), name="vacation_valid_range"),
        ]

    def __str__(self) -> str:
        return f"{self.member} · {self.start} — {self.end}"


class DayPlan(models.Model):
    date = models.DateField("дата", db_index=True)
    title = models.CharField("название", max_length=200)
    details = models.TextField("подробности", blank=True)

    class Meta:
        ordering = ["date", "id"]
        verbose_name = "план на день"
        verbose_name_plural = "планы на день"

    def __str__(self) -> str:
        return self.title


class MonthTask(models.Model):
    month = models.DateField("месяц", db_index=True, help_text="Укажите первое число месяца.")
    title = models.CharField("название", max_length=200)
    details = models.TextField("подробности", blank=True)
    done = models.BooleanField("выполнена", default=False)

    class Meta:
        ordering = ["month", "done", "id"]
        verbose_name = "задача месяца"
        verbose_name_plural = "задачи месяца"
        constraints = [
            models.CheckConstraint(check=Q(month__day=1), name="task_first_day_of_month"),
        ]

    def __str__(self) -> str:
        return self.title


class Meeting(models.Model):
    date = models.DateField("дата встречи", db_index=True)
    place = models.CharField("место", max_length=160)
    author = models.ForeignKey(Member, models.PROTECT, verbose_name="кто отметил")
    people = models.ManyToManyField(Member, verbose_name="с кем встретились", related_name="meetings")

    class Meta:
        ordering = ["date", "id"]
        verbose_name = "состоявшаяся встреча"
        verbose_name_plural = "состоявшиеся встречи"

    def clean(self) -> None:
        super().clean()
        if self.date and self.date > timezone.localdate():
            raise ValidationError({"date": "Укажите дату состоявшейся встречи."})

    def __str__(self) -> str:
        return f"{self.place} · {self.date}"


class BotDraft(models.Model):
    update_id = models.BigIntegerField(unique=True)
    member = models.ForeignKey(Member, models.CASCADE)
    date = models.DateField()
    title = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved = models.BooleanField(default=False)


class BotCursor(models.Model):
    next_update = models.BigIntegerField(default=0)


class ReminderDelivery(models.Model):
    telegram_id = models.PositiveBigIntegerField()
    event_date = models.DateField()
    days_before = models.PositiveSmallIntegerField()
    event_key = models.CharField(max_length=80)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["telegram_id", "event_date", "days_before", "event_key"],
                name="unique_reminder_delivery",
            ),
        ]
