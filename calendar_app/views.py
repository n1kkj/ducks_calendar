from calendar import monthrange
from collections import Counter
from datetime import date, timedelta
from functools import wraps
from typing import Callable

from django import forms
from django.conf import settings
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .models import AnnualEvent, DayPlan, Meeting, Member, MonthTask, Vacation
from .production import PRODUCTION_CALENDARS, production_day
from .telegram import verified_user_id


def member_required(view: Callable) -> Callable:
    @never_cache
    @wraps(view)
    def protected(request: HttpRequest) -> JsonResponse:
        telegram_id = verified_user_id(request.headers.get("X-Telegram-Init-Data", ""))
        if telegram_id is None:
            return JsonResponse(
                {"error": "Откройте календарь заново через кнопку в Telegram."}, status=401,
            )
        member = Member.objects.filter(telegram_id=telegram_id, active=True).first()
        if member is None:
            return JsonResponse({"error": "Доступ есть только у участников календаря."}, status=403)
        return view(request, member)

    return protected


@require_GET
@xframe_options_exempt
def app(request: HttpRequest) -> HttpResponse:
    response = render(request, "calendar_app/index.html")
    response["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' https://telegram.org; "
        "style-src 'self'; frame-ancestors 'self' https://web.telegram.org"
    )
    return response


def annual_date(month: int, day: int, year: int) -> date:
    return date(year, month, min(day, monthrange(year, month)[1]))


def meeting_item(meeting: Meeting) -> dict:
    people = [person.name for person in meeting.people.all() if person.pk != meeting.author_id]
    return {
        "id": meeting.pk, "date": meeting.date, "place": meeting.place,
        "author": meeting.author.name, "people": people,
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
            birthdays[person.name, day] = {"name": person.name, "date": day}

    anniversaries = []
    for event in AnnualEvent.objects.filter(month=first.month):
        day = annual_date(event.month, event.day, first.year)
        item = {"name": event.name, "date": day}
        if event.kind == AnnualEvent.Kind.BIRTHDAY:
            birthdays[event.name, day] = item
        elif event.kind == AnnualEvent.Kind.ANNIVERSARY:
            anniversaries.append(item)

    vacations = Vacation.objects.filter(start__lte=last, end__gte=first).select_related("member")
    meetings = Meeting.objects.filter(date__range=(first, last)).select_related("author")
    return JsonResponse({
        "month": raw_month,
        "today": today,
        "member": {"id": member.pk, "name": member.name},
        "members": [{"id": person.pk, "name": person.name} for person in members],
        "production": {
            "country": country, "year": year,
            "available": (country, year) in PRODUCTION_CALENDARS and first.year == year,
        },
        "days": days,
        "vacations": [
            {"name": item.member.name, "start": item.start, "end": item.end, "note": item.note}
            for item in vacations
        ],
        "plans": list(DayPlan.objects.filter(date__range=(first, last)).values(
            "date", "title", "details",
        )),
        "tasks": list(MonthTask.objects.filter(month=first).values("title", "details", "done")),
        "birthdays": list(birthdays.values()),
        "anniversaries": anniversaries,
        "meetings": [meeting_item(item) for item in meetings.prefetch_related("people")],
    })


class MeetingForm(forms.ModelForm):
    class Meta:
        model = Meeting
        fields = ("date", "place", "people")

    def __init__(self, data: object, member: Member) -> None:
        super().__init__(data=data)
        self.fields["people"].queryset = Member.objects.filter(active=True).exclude(pk=member.pk)

    def clean_place(self) -> str:
        return " ".join(self.cleaned_data["place"].split())


class DayPlanForm(forms.ModelForm):
    class Meta:
        model = DayPlan
        fields = ("date", "title", "details")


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
    plan = form.save()
    return JsonResponse({
        "date": plan.date, "title": plan.title, "details": plan.details,
    }, status=201)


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
    return JsonResponse(meeting_item(meeting), status=201)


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
    meetings = meetings.select_related("author").prefetch_related("people")
    places = Counter()
    place_names = {}
    people = Counter()
    person_names = {}
    for meeting in meetings:
        place = " ".join(meeting.place.split())
        key = place.casefold()
        places[key] += 1
        place_names.setdefault(key, place)
        attendees = {person.pk: person.name for person in meeting.people.all()}
        attendees[meeting.author_id] = meeting.author.name
        people.update(attendees.keys())
        person_names.update(attendees)
    return JsonResponse({
        "year": year, "available": True, "total": sum(places.values()),
        "places": [{"name": place_names[key], "count": count} for key, count in places.most_common()],
        "people": [{"name": person_names[key], "count": count} for key, count in people.most_common()],
    })
