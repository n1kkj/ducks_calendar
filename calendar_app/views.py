import hashlib
import json
import re

from calendar import monthrange
from collections import Counter
from datetime import date, timedelta
from functools import wraps
from typing import Callable

from django import forms
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .models import AnnualEvent, CalendarDrawing, Contact, DayPlan, Meeting, Member, MonthTask, Vacation
from .production import PRODUCTION_CALENDARS, production_day
from .recurrence import annual_date
from .reminders import scheduled_events
from .telegram import verified_user_id


def member_required(view: Callable) -> Callable:
    @never_cache
    @wraps(view)
    def protected(request: HttpRequest, **kwargs: object) -> JsonResponse:
        telegram_id = verified_user_id(request.headers.get("X-Telegram-Init-Data", ""))
        if telegram_id is None:
            return JsonResponse(
                {"error": "Откройте календарь заново через кнопку в Telegram."}, status=401,
            )
        member = Member.objects.filter(telegram_id=telegram_id, active=True).first()
        if member is None:
            return JsonResponse({"error": "Доступ есть только у участников календаря."}, status=403)
        return view(request, member, **kwargs)

    return protected


@never_cache
@require_GET
@xframe_options_exempt
def app(request: HttpRequest) -> HttpResponse:
    response = render(request, "calendar_app/index.html")
    response["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' https://telegram.org; "
        "style-src 'self'; frame-ancestors 'self' https://web.telegram.org"
    )
    return response


def meeting_item(meeting: Meeting) -> dict:
    attendees = [person for person in meeting.people.all() if person.pk != meeting.author_id]
    names = meeting.attendees()
    names.pop(("member", meeting.author_id))
    time = meeting.time.strftime("%H:%M") if meeting.time else ""
    return {
        "id": meeting.pk, "date": meeting.date, "time": time, "place": meeting.place, "title": meeting.label,
        "author": meeting.author.name, "people": list(names.values()),
        "edit": {"kind": "meeting", "id": meeting.pk, "fields": {
            "date": meeting.date, "time": time, "title": meeting.title, "place": meeting.place,
            "contacts": [{"id": item.pk, "name": item.name} for item in meeting.contacts.all()],
            "guests": [{"id": guest.pk, "name": guest.name} for guest in meeting.guests.all()],
            "people": [{"id": person.pk, "name": person.name} for person in attendees],
        }, "author": meeting.author_id},
    }


@require_GET
@member_required
def calendar_month(request: HttpRequest, member: Member) -> JsonResponse:
    today = timezone.localdate()
    raw_month = request.GET.get("month", today.isoformat()[:7])
    try:
        first = date.fromisoformat(f"{raw_month}-01")
        if first.isoformat()[:7] != raw_month:
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "Укажите месяц в формате ГГГГ-ММ."}, status=400)
    last = first.replace(day=monthrange(first.year, first.month)[1])
    country = settings.PRODUCTION_CALENDAR_COUNTRY
    year = settings.PRODUCTION_CALENDAR_YEAR
    days = []
    for offset in range(last.day):
        day = first + timedelta(days=offset)
        days.append({"date": day, "production": production_day(day, country, year)})

    members = list(Member.objects.filter(active=True))
    birthdays = {}
    for person in members:
        if person.birthday and person.birthday.month == first.month:
            day = annual_date(person.birthday.month, person.birthday.day, first.year)
            birthdays[person.name, day] = {
                "name": person.name, "date": day, "edit": {
                    "kind": "member-birthday", "id": person.pk, "fields": {"birthday": person.birthday},
                },
            }

    anniversaries = []
    for event in AnnualEvent.objects.filter(month=first.month):
        day = annual_date(event.month, event.day, first.year)
        item = {"name": event.name, "date": day, "edit": {
            "kind": "annual", "id": event.pk, "fields": {
                "name": event.name, "month": event.month, "day": event.day,
            },
        }}
        if event.kind == AnnualEvent.Kind.BIRTHDAY:
            birthdays[event.name, day] = item
        elif event.kind == AnnualEvent.Kind.ANNIVERSARY:
            anniversaries.append(item)

    guests = list(AnnualEvent.objects.filter(kind=AnnualEvent.Kind.BIRTHDAY).order_by("name", "pk"))
    vacations = Vacation.objects.filter(start__lte=last, end__gte=first).select_related("member")
    meetings = Meeting.objects.filter(date__range=(first, last)).select_related("author")
    return JsonResponse({
        "month": raw_month,
        "today": today,
        "member": {"id": member.pk, "name": member.name},
        "members": [{"id": person.pk, "name": person.name} for person in members],
        "meeting_guests": [{"id": guest.pk, "name": guest.name} for guest in guests],
        "meeting_options": meeting_options(member, guests, today),
        "upcoming": upcoming_events(today),
        "production": {
            "country": country, "year": year,
            "available": (country, year) in PRODUCTION_CALENDARS and first.year == year,
        },
        "days": days,
        "vacations": [
            {"name": item.member.name, "start": item.start, "end": item.end, "note": item.note,
             "edit": {"kind": "vacation", "id": item.pk, "fields": {
                 "start": item.start, "end": item.end, "note": item.note,
             }}}
            for item in vacations
        ],
        "plans": [plan_item(item) for item in DayPlan.objects.filter(date__range=(first, last))],
        "tasks": list(MonthTask.objects.filter(month=first).values("title", "details", "done")),
        "birthdays": list(birthdays.values()),
        "anniversaries": anniversaries,
        "meetings": [meeting_item(item) for item in meetings.prefetch_related("people", "guests", "contacts")],
    })


class MeetingForm(forms.ModelForm):
    class Meta:
        model = Meeting
        fields = ("date", "time", "title", "place", "people", "guests", "contacts")

    def __init__(self, data: object, member: Member, instance: Meeting | None = None) -> None:
        super().__init__(data=data, instance=instance)
        people = Member.objects.filter(active=True)
        if instance is not None:
            people = people | instance.people.all()
        self.fields["people"].queryset = people.exclude(pk=member.pk).distinct()

    def clean(self) -> dict:
        cleaned = super().clean()
        new_contact = " ".join(self.data.get("new_contact", "").split())
        if len(new_contact) > 120:
            self.add_error("contacts", "Имя должно быть не длиннее 120 символов.")
        if not any(cleaned.get(field) for field in ("people", "guests", "contacts")) and not new_contact:
            self.add_error("guests", "Выберите, с кем была или будет встреча.")
        cleaned["new_contact"] = new_contact
        return cleaned

    def add_new_contact(self, meeting: Meeting) -> None:
        name = self.cleaned_data["new_contact"]
        if name:
            contact, _ = Contact.objects.get_or_create(name_key=name.casefold(), defaults={"name": name})
            meeting.contacts.add(contact)

    def clean_place(self) -> str:
        return " ".join(self.cleaned_data["place"].split())


class DayPlanForm(forms.ModelForm):
    class Meta:
        model = DayPlan
        fields = ("date", "title", "time", "place", "details")


@csrf_exempt
@require_POST
@member_required
def create_plan(request: HttpRequest, member: Member) -> JsonResponse:
    form = DayPlanForm(request.POST)
    if not form.is_valid():
        return JsonResponse(
            {"error": "Проверьте данные задачи.", "fields": form.errors.get_json_data()},
            status=400,
        )
    return JsonResponse(plan_item(form.save()), status=201)


# Авторизация API использует подписанный заголовок, независимый от cookies.
@csrf_exempt
@require_POST
@member_required
@transaction.atomic
def create_meeting(request: HttpRequest, member: Member) -> JsonResponse:
    form = MeetingForm(request.POST, member)
    if not form.is_valid():
        return JsonResponse(
            {"error": "Проверьте данные встречи.", "fields": form.errors.get_json_data()},
            status=400,
        )
    meeting = form.save(commit=False)
    meeting.author = member
    meeting.save()
    form.save_m2m()
    form.add_new_contact(meeting)
    return JsonResponse(meeting_item(meeting), status=201)


@csrf_exempt
@require_POST
@member_required
def set_plan_completion(request: HttpRequest, member: Member, pk: int) -> JsonResponse:
    value = request.POST.get("done")
    if value not in ("true", "false"):
        return JsonResponse({"error": "Укажите статус задачи."}, status=400)
    if not 1 <= pk < 2**63 or not DayPlan.objects.filter(pk=pk).update(done=value == "true"):
        return JsonResponse({"error": "Задача не найдена."}, status=404)
    return JsonResponse({"done": value == "true"})


def plan_item(plan: DayPlan) -> dict:
    fields = {
        "date": plan.date, "title": plan.title, "time": plan.time.strftime("%H:%M") if plan.time else "",
        "place": plan.place, "details": plan.details,
    }
    return {**fields, "done": plan.done, "edit": {
        "kind": "plan", "id": plan.pk, "done": plan.done, "fields": fields,
    }}


EDIT_FIELDS = {
    "plan": (DayPlan, DayPlanForm.Meta.fields),
    "annual": (AnnualEvent, ("name", "month", "day")),
    "vacation": (Vacation, ("start", "end", "note")),
    "member-birthday": (Member, ("birthday",)),
    "meeting": (Meeting, MeetingForm.Meta.fields),
}


@csrf_exempt
@require_http_methods(["POST", "DELETE"])
@member_required
@transaction.atomic
def update_event(request: HttpRequest, member: Member, kind: str, pk: int) -> JsonResponse:
    if kind not in EDIT_FIELDS or not 1 <= pk < 2**63:
        return JsonResponse({"error": "Запись не найдена."}, status=404)
    if request.method == "DELETE" and kind not in ("plan", "meeting"):
        return JsonResponse({"error": "Эту запись нельзя удалить здесь."}, status=405)
    model, fields = EDIT_FIELDS[kind]
    instance = model.objects.filter(pk=pk).first()
    if instance is None or (kind == "member-birthday" and not instance.active):
        return JsonResponse({"error": "Запись не найдена."}, status=404)
    if request.method == "DELETE":
        instance.delete()
        return JsonResponse({"deleted": True})
    if kind == "meeting":
        form = MeetingForm(request.POST, instance.author, instance)
    else:
        if kind == "plan" and "done" in request.POST:
            fields = (*fields, "done")
        form_class = forms.modelform_factory(model, fields=fields)
        form = form_class(request.POST, instance=instance)
    if not form.is_valid():
        return JsonResponse(
            {"error": "Проверьте данные события.", "fields": form.errors.get_json_data()},
            status=400,
        )
    saved = form.save()
    if kind == "meeting":
        form.add_new_contact(saved)
    return JsonResponse({"saved": True})


@require_GET
@member_required
def year_review(request: HttpRequest, member: Member) -> JsonResponse:
    today = timezone.localdate()
    try:
        year = int(request.GET.get("year", today.year))
        first, last = date(year, 1, 1), date(year, 12, 31)
    except ValueError:
        return JsonResponse({"error": "Укажите корректный год."}, status=400)
    if today < date(year, 12, 1):
        return JsonResponse({"year": year, "available": False})

    meetings = Meeting.objects.filter(date__range=(first, min(last, today)))
    meetings = meetings.select_related("author").prefetch_related("people", "guests", "contacts")
    places = Counter()
    place_names = {}
    people = Counter()
    person_names = {}
    for meeting in meetings:
        place = " ".join(meeting.place.split())
        key = place.casefold()
        if place:
            places[key] += 1
            place_names.setdefault(key, place)
        attendees = meeting.attendees()
        people.update(attendees.keys())
        person_names.update(attendees)
    return JsonResponse({
        "year": year, "available": True, "total": len(meetings),
        "places": [{"name": place_names[key], "count": count} for key, count in places.most_common()],
        "people": [{"name": person_names[key], "count": count} for key, count in people.most_common()],
    })


@require_GET
@member_required
def meeting_stats_2027(request: HttpRequest, member: Member) -> JsonResponse:
    start, end = date(2027, 1, 1), date(2027, 12, 31)
    people = {
        ("member", person.pk): person.name for person in Member.objects.filter(active=True)
    }
    for guest in AnnualEvent.objects.filter(kind=AnnualEvent.Kind.BIRTHDAY):
        key = ("member", guest.member_id) if guest.member_id else ("guest", guest.pk)
        people.setdefault(key, guest.name)
    for contact in Contact.objects.all():
        people["contact", contact.pk] = contact.name
    meetings = Meeting.objects.filter(date__range=(start, end)).select_related("author")
    rows = []
    for meeting in meetings.prefetch_related("people", "guests", "contacts").order_by("date", "id"):
        attendees = meeting.attendees()
        for key, name in attendees.items():
            people.setdefault(key, name)
        rows.append({
            "title": meeting.label, "date": meeting.date,
            "time": meeting.time.strftime("%H:%M") if meeting.time else "",
            "attendees": [f"{kind}:{pk}" for kind, pk in attendees],
        })
    return JsonResponse({
        "people": [
            {"id": f"{kind}:{pk}", "name": name}
            for (kind, pk), name in sorted(people.items(), key=lambda entry: (entry[1].casefold(), entry[0]))
        ],
        "meetings": rows,
    })


def meeting_options(member: Member, guests: list, today: date) -> list:
    viewer = ("member", member.pk)
    counts = Counter()
    meetings = Meeting.objects.filter(
        Q(author=member) | Q(people=member) | Q(guests__member=member),
        date__lte=today,
    ).distinct().select_related("author")
    for meeting in meetings.prefetch_related("people", "guests", "contacts"):
        counts.update(key for key in meeting.attendees() if key != viewer)
    options = []
    for guest in guests:
        key = ("member", guest.member_id) if guest.member_id else ("guest", guest.pk)
        options.append((counts[key], {"id": guest.pk, "name": guest.name, "field": "guests"}))
    for contact in Contact.objects.all():
        options.append((counts["contact", contact.pk], {
            "id": contact.pk, "name": contact.name, "field": "contacts",
        }))
    options.sort(key=lambda entry: (-entry[0], entry[1]["name"].casefold()))
    return [option for _, option in options]


def upcoming_events(today: date) -> list:
    end = today + timedelta(days=6)
    meetings = Meeting.objects.filter(date__range=(today, end)).select_related("author")
    by_day = {}
    for meeting in meetings.prefetch_related("people", "guests", "contacts").order_by("date", "time", "id"):
        by_day.setdefault(meeting.date, []).append({
            "title": meeting.label, "date": meeting.date,
            "time": meeting.time.strftime("%H:%M") if meeting.time else "",
            "people": list(meeting.attendees().values()),
        })
    result = []
    for offset in range(7):
        day = today + timedelta(days=offset)
        for key, title in scheduled_events(day):
            if key.startswith("meeting:"):
                continue
            result.append({"title": title, "date": day, "time": "", "people": []})
        result.extend(by_day.get(day, []))
    return result


@require_GET
@member_required
def year_highlights(request: HttpRequest, member: Member, year: int) -> JsonResponse:
    if not 1 <= year <= 9999:
        return JsonResponse({"error": "Укажите корректный год."}, status=400)
    highlights = {}
    country = settings.PRODUCTION_CALENDAR_COUNTRY
    calendar_year = settings.PRODUCTION_CALENDAR_YEAR
    if year == calendar_year:
        for month in range(1, 13):
            for day in range(1, monthrange(year, month)[1] + 1):
                when = date(year, month, day)
                production = production_day(when, country, calendar_year)
                if production:
                    highlights.setdefault(when.isoformat(), []).append("off")
    for event in AnnualEvent.objects.all():
        day = annual_date(event.month, event.day, year).isoformat()
        highlights.setdefault(day, []).append(event.kind)
    for birthday in Member.objects.filter(active=True, birthday__isnull=False).values_list("birthday", flat=True):
        day = annual_date(birthday.month, birthday.day, year).isoformat()
        highlights.setdefault(day, []).append("birthday")
    return JsonResponse({"days": highlights})


def valid_stroke(stroke: object) -> bool:
    if not isinstance(stroke, dict):
        return False
    color = stroke.get("color")
    width = stroke.get("width")
    points = stroke.get("points")
    return (
        isinstance(color, str) and re.fullmatch(r"#[a-fA-F0-9]{6}", color) is not None
        and stroke.get("tool") in ("pen", "marker", "eraser")
        and type(width) is int and 1 <= width <= 30
        and isinstance(points, list) and 1 <= len(points) <= 400
        and all(
            isinstance(point, list) and len(point) == 2
            and all(type(value) is int and 0 <= value <= 10000 for value in point)
            for point in points
        )
    )


@csrf_exempt
@require_http_methods(["GET", "POST"])
@member_required
def calendar_drawing(request: HttpRequest, member: Member, period: str) -> JsonResponse:
    if not re.fullmatch(r"(?!0000)[0-9]{4}(?:-(?:0[1-9]|1[0-2]))?", period):
        return JsonResponse({"error": "Холст не найден."}, status=404)
    if request.method == "GET":
        drawing = CalendarDrawing.objects.filter(period=period).first()
        return JsonResponse({
            "strokes": drawing.strokes if drawing else [],
            "revision": drawing.revision if drawing else 0,
        })
    try:
        if len(request.body) > 16000:
            raise ValueError
        data = json.loads(request.body)
        action = data["action"]
        stroke_id = data["id"]
        stroke = data.get("stroke")
        if not isinstance(stroke_id, str) or not re.fullmatch(r"[a-zA-Z0-9-]{1,64}", stroke_id):
            raise ValueError
        if action not in ("add", "remove") or (action == "add" and not valid_stroke(stroke)):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError):
        return JsonResponse({"error": "Проверьте данные рисунка."}, status=400)

    for _ in range(5):
        drawing, _ = CalendarDrawing.objects.get_or_create(period=period)
        strokes = drawing.strokes
        existing = next((item for item in strokes if item["id"] == stroke_id), None)
        if action == "add" and existing is None:
            if len(strokes) >= 300:
                return JsonResponse({"error": "На холсте достигнут лимит штрихов."}, status=400)
            strokes = [*strokes, {
                "id": stroke_id, "tool": stroke["tool"], "color": stroke["color"],
                "width": stroke["width"], "points": stroke["points"], "author": member.pk,
            }]
        elif action == "remove" and existing is not None:
            if existing["author"] != member.pk:
                return JsonResponse({"error": "Отменить можно только свой штрих."}, status=409)
            strokes = [item for item in strokes if item["id"] != stroke_id]
        else:
            return JsonResponse({"strokes": strokes, "revision": drawing.revision})
        revision = drawing.revision + 1
        if CalendarDrawing.objects.filter(pk=drawing.pk, revision=drawing.revision).update(
            strokes=strokes, revision=revision,
        ):
            return JsonResponse({"strokes": strokes, "revision": revision})
    return JsonResponse({"error": "Холст обновился. Попробуйте ещё раз."}, status=409)


@never_cache
@require_GET
def widget(request: HttpRequest) -> JsonResponse:
    match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", request.headers.get("Authorization", ""))
    if not match or not Member.objects.filter(
        active=True, widget_key_hash=hashlib.sha256(match[1].encode()).hexdigest(),
    ).exists():
        return JsonResponse({"error": "Проверьте ключ виджета."}, status=401)
    now = timezone.localtime()
    today = now.date()
    meetings = Meeting.objects.filter(
        date__range=(today, today + timedelta(days=6)),
    ).exclude(date=today, time__lt=now.time().replace(second=0, microsecond=0)).order_by("date", "time", "id")
    return JsonResponse({"meetings": [
        {"title": item.label, "date": item.date, "time": item.time.strftime("%H:%M") if item.time else ""}
        for item in meetings[:3]
    ]})
