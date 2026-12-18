from datetime import date

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q


class Member(models.Model):
    widget_key_hash = models.CharField(max_length=64, blank=True, editable=False)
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
    member = models.ForeignKey(
        Member, models.SET_NULL, blank=True, null=True, verbose_name="аккаунт участника",
    )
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
    time = models.TimeField("время", null=True, blank=True)
    place = models.CharField("адрес", max_length=160, blank=True)
    date = models.DateField("дата", db_index=True)
    title = models.CharField("название", max_length=200)
    details = models.TextField("подробности", blank=True)
    done = models.BooleanField("выполнено", default=False)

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


class Contact(models.Model):
    name = models.CharField("имя", max_length=120)
    name_key = models.CharField(max_length=360, unique=True, editable=False)

    class Meta:
        verbose_name = "контакт"
        verbose_name_plural = "контакты"

    def clean(self) -> None:
        super().clean()
        key = " ".join(self.name.split()).casefold()
        if not key:
            raise ValidationError({"name": "Укажите имя."})
        if Contact.objects.filter(name_key=key).exclude(pk=self.pk).exists():
            raise ValidationError({"name": "Этот контакт уже есть."})

    def save(self, *args: object, **kwargs: object) -> None:
        self.name = " ".join(self.name.split())
        self.name_key = self.name.casefold()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class Meeting(models.Model):
    date = models.DateField("дата встречи", db_index=True)
    time = models.TimeField("время", null=True, blank=True)
    title = models.CharField("название", max_length=200, blank=True)
    place = models.CharField("место", max_length=160, blank=True)
    author = models.ForeignKey(Member, models.PROTECT, verbose_name="кто отметил")
    people = models.ManyToManyField(
        Member, blank=True, verbose_name="участники старых записей", related_name="meetings",
    )
    guests = models.ManyToManyField(
        AnnualEvent, blank=True, verbose_name="с кем встретились",
        limit_choices_to={"kind": AnnualEvent.Kind.BIRTHDAY},
    )

    contacts = models.ManyToManyField(Contact, blank=True, verbose_name="другие гости")

    class Meta:
        ordering = ["date", "id"]
        verbose_name = "встреча"
        verbose_name_plural = "встречи"

    def clean(self) -> None:
        super().clean()
        if not (self.title or self.place):
            raise ValidationError({"title": "Укажите название встречи."})

    @property
    def label(self) -> str:
        return self.title or self.place

    def attendees(self) -> dict:
        attendees = {("member", person.pk): person.name for person in self.people.all()}
        for guest in self.guests.all():
            key = ("member", guest.member_id) if guest.member_id else ("guest", guest.pk)
            attendees.setdefault(key, guest.name)
        attendees.update({("contact", contact.pk): contact.name for contact in self.contacts.all()})
        attendees["member", self.author_id] = self.author.name
        return attendees

    def __str__(self) -> str:
        return f"{self.label} · {self.date}"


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


class CalendarDrawing(models.Model):
    period = models.CharField(max_length=7, unique=True)
    strokes = models.JSONField(default=list)
    revision = models.PositiveIntegerField(default=0)
