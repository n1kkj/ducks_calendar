from datetime import date, timedelta

from ducks.telegram_api import TelegramClient

from .models import Meeting, Member
from .reminders import send_once


def member_stats(member: Member, meetings: list) -> str:
    meetings_count = 0
    authored_count = 0
    companions = set()
    places = set()
    member_key = ("member", member.pk)
    for meeting in meetings:
        attendees = set(meeting.attendees())
        if member_key not in attendees:
            continue
        meetings_count += 1
        authored_count += int(meeting.author_id == member.pk)
        companions.update(attendees - {member_key})
        if meeting.place:
            places.add(" ".join(meeting.place.casefold().split()))
    return (
        f"Встреч с вашим участием: {meetings_count}\n"
        f"Встреч, записанных вами: {authored_count}\n"
        f"Разных собеседников: {len(companions)}\n"
        f"Разных мест: {len(places)}"
    )


def send_weekly_digest(client: TelegramClient, monday: date) -> None:
    if monday.weekday() != 0:
        return
    start = monday - timedelta(days=7)
    end = monday - timedelta(days=1)
    meetings = list(Meeting.objects.filter(
        date__range=(start, end),
    ).select_related("author").prefetch_related("people", "guests", "contacts"))
    for member in Member.objects.filter(active=True):
        text = f"Ваша статистика · {start:%d.%m}–{end:%d.%m}\n{member_stats(member, meetings)}"
        send_once(client, member.telegram_id, monday, "weekly-digest", 0, text)
