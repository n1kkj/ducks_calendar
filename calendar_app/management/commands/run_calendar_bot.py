import re
import time
from datetime import date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, transaction
from django.utils import timezone

from calendar_app.models import BotCursor, BotDraft, DayPlan, Member
from ducks.telegram_api import TelegramClient, TelegramError

FORMAT = "Отправьте «число месяц - событие», например «28 ноября - днд». Без года выберу ближайшую такую дату."
MONTHS = {
    "январь": 1, "января": 1, "февраль": 2, "февраля": 2,
    "март": 3, "марта": 3, "апрель": 4, "апреля": 4,
    "май": 5, "мая": 5, "июнь": 6, "июня": 6,
    "июль": 7, "июля": 7, "август": 8, "августа": 8,
    "сентябрь": 9, "сентября": 9, "октябрь": 10, "октября": 10,
    "ноябрь": 11, "ноября": 11, "декабрь": 12, "декабря": 12,
}


def polling_error(error: TelegramError | OperationalError) -> str:
    if isinstance(error, OperationalError):
        return "База календаря временно недоступна."
    if error.status == 409:
        return "Telegram вернул HTTP 409. Проверьте, отключён ли webhook и запущен ли только один обработчик этого бота."
    if error.status == 401:
        return "Telegram отклонил токен бота (HTTP 401). Проверьте TELEGRAM_BOT_TOKEN."
    return str(error)


def parse_event(text: str) -> tuple | None:
    match = re.fullmatch(
        r"\s*(\d{4}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}\.\d{4}|\d{1,2}\s+[а-яё]+)\s*[-–—]\s*(.+?)\s*",
        text, re.IGNORECASE,
    )
    if not match or not match[2].strip() or len(match[2].strip()) > 200:
        return None
    try:
        if "-" in match[1]:
            when = date.fromisoformat(match[1])
        elif "." in match[1]:
            day, month, year = map(int, match[1].split("."))
            when = date(year, month, day)
        else:
            day_text, month_text = match[1].casefold().split()
            today = timezone.localdate()
            month = MONTHS[month_text]
            anchor = date(2000, month, int(day_text))
            when = next_date(anchor, today)
    except (KeyError, ValueError):
        return None
    return when, match[2].strip()


def next_date(anchor: date, today: date) -> date:
    for year in range(today.year, min(today.year + 9, 10000)):
        try:
            day = anchor.replace(year=year)
        except ValueError:
            continue
        if day >= today:
            return day
    raise ValueError("Следующая дата недоступна.")


def prompt_for_event(client: TelegramClient, member: Member, update_id: int, text: str) -> None:
    event = parse_event(text)
    if event is None:
        client.send(member.telegram_id, FORMAT)
        return
    when, title = event
    draft, _ = BotDraft.objects.get_or_create(
        update_id=update_id, defaults={"member": member, "date": when, "title": title},
    )
    if draft.resolved or draft.member_id != member.pk:
        return
    client.send(member.telegram_id, f"Дата: {draft.date:%d.%m.%Y}\nСобытие: {draft.title}", [[
        {"text": "Подтвердить", "callback_data": f"save:{draft.pk}"},
        {"text": "Редактировать", "callback_data": f"edit:{draft.pk}"},
    ]])


@transaction.atomic
def resolve_draft(member: Member, draft_id: int, action: str) -> str:
    draft = BotDraft.objects.filter(pk=draft_id, member=member).first()
    if draft is None or draft.resolved or draft.created_at < timezone.now() - timedelta(days=7):
        return "Это подтверждение уже закрыто или устарело."
    changed = BotDraft.objects.filter(pk=draft.pk, resolved=False).update(resolved=True)
    if not changed:
        return "Это подтверждение уже закрыто."
    if action == "edit":
        return "Отправьте исправленную запись."
    DayPlan.objects.create(date=draft.date, title=draft.title)
    return "Событие добавлено в календарь."


def handle_update(client: TelegramClient, update: dict) -> None:
    callback = update.get("callback_query")
    message = callback.get("message", {}) if callback else update.get("message", {})
    chat = message.get("chat", {})
    sender = (callback or message).get("from", {})
    if chat.get("type") != "private" or chat.get("id") != sender.get("id"):
        return
    member = Member.objects.filter(telegram_id=sender["id"], active=True).first()
    if callback:
        match = re.fullmatch(r"(save|edit):([0-9]{1,18})", callback.get("data", ""))
        answer = "Действие недоступно."
        if match and member:
            answer = resolve_draft(member, int(match[2]), match[1])
        client.call("answerCallbackQuery", {"callback_query_id": callback["id"], "text": answer})
        if answer == "Отправьте исправленную запись.":
            client.send(member.telegram_id, FORMAT)
    elif member:
        prompt_for_event(client, member, update["update_id"], message.get("text", ""))
    else:
        client.send(sender["id"], "Доступ к календарю выдаёт администратор.")


class Command(BaseCommand):
    help = "Принимает сообщения и подтверждения из личного чата Telegram."

    def handle(self, *args: object, **options: object) -> None:
        try:
            client = TelegramClient.from_environment()
        except ValueError as error:
            raise CommandError(str(error)) from None
        cursor, _ = BotCursor.objects.get_or_create(pk=1)
        self.stdout.write("Начинаем опрос Telegram через прокси.")
        connected = False
        while True:
            try:
                updates = client.call("getUpdates", {
                    "offset": cursor.next_update, "timeout": 25,
                    "allowed_updates": ["message", "callback_query"],
                }, timeout=35)
                if not connected:
                    self.stdout.write("Telegram принимает запросы бота через прокси.")
                    connected = True
                if not updates and cursor.next_update:
                    BotCursor.objects.filter(pk=cursor.pk).update(next_update=0)
                    cursor.next_update = 0
                for update in updates:
                    try:
                        handle_update(client, update)
                    except TelegramError as error:
                        if error.status not in (400, 403):
                            raise
                        self.stderr.write(f"Telegram отклонил ответ на обновление: HTTP {error.status}.")
                    next_update = update["update_id"] + 1
                    BotCursor.objects.filter(pk=cursor.pk).update(next_update=next_update)
                    cursor.next_update = next_update
            except (TelegramError, OperationalError) as error:
                connected = False
                self.stderr.write(f"{polling_error(error)} Повтор через 10 секунд.")
                time.sleep(10)
