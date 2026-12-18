import hashlib
import hmac
import json
import time
from datetime import date, timedelta
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings

from .management.commands.run_calendar_bot import handle_update, parse_event
from .models import AnnualEvent, BotDraft, DayPlan, Meeting, Member, MonthTask, ReminderDelivery, Vacation
from .reminders import send_reminders
from .weekly import send_weekly_digest

TOKEN = "local-test-token"


def signed_data(user_id: int, age: int = 0) -> str:
    data = {
        "auth_date": str(int(time.time()) - age),
        "signature": "test-signature",
        "user": json.dumps({"id": user_id, "first_name": "Тест"}),
    }
    message = "\n".join(f"{key}={data[key]}" for key in sorted(data))
    key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    data["hash"] = hmac.new(key, message.encode(), hashlib.sha256).hexdigest()
    return urlencode(data)


@override_settings(
    TELEGRAM_BOT_TOKEN=TOKEN, TELEGRAM_INIT_DATA_MAX_AGE=3600, SECURE_SSL_REDIRECT=False,
    PRODUCTION_CALENDAR_COUNTRY="RU", PRODUCTION_CALENDAR_YEAR=2026,
)
class CalendarTests(TestCase):
    def setUp(self) -> None:
        self.alice = Member.objects.create(name="Алиса", telegram_id=101, birthday="2000-02-29")
        self.bob = Member.objects.create(name="Борис", telegram_id=102, birthday="2000-01-09")
        self.inactive = Member.objects.create(name="Вера", telegram_id=103, active=False)
        self.headers = {"X-Telegram-Init-Data": signed_data(101)}

    def test_telegram_access(self) -> None:
        client = Client(enforce_csrf_checks=True)
        for url in ("/api/calendar/", "/api/review/"):
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code, 401)
                for data in (
                    signed_data(101, age=3601), signed_data(101, age=-60),
                    signed_data(101).replace("101", "999", 1), signed_data(101) + "&hash=0",
                ):
                    self.assertEqual(client.get(url, HTTP_X_TELEGRAM_INIT_DATA=data).status_code, 401)
                for user_id in (103, 999):
                    self.assertEqual(client.get(
                        url, HTTP_X_TELEGRAM_INIT_DATA=signed_data(user_id),
                    ).status_code, 403)
                response = client.get(url, headers=self.headers)
                self.assertEqual(response.status_code, 200)
                self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(client.post("/api/meetings/").status_code, 401)
        self.assertEqual(client.post(
            "/api/meetings/", HTTP_X_TELEGRAM_INIT_DATA=signed_data(103),
        ).status_code, 403)
        Member.objects.filter(pk=self.alice.pk).update(active=False)
        self.assertEqual(client.get("/api/calendar/", headers=self.headers).status_code, 403)

    def test_calendar_contents(self) -> None:
        Vacation.objects.create(member=self.alice, start="2025-12-31", end="2026-01-02")
        DayPlan.objects.create(date="2026-01-09", title="Кино")
        MonthTask.objects.create(month="2026-01-01", title="Список подарков")
        response = self.client.get("/api/calendar/?month=2026-01", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["vacations"][0]["start"], "2025-12-31")
        self.assertEqual(data["days"][0]["production"]["kind"], "holiday")
        self.assertEqual(data["days"][8]["production"]["kind"], "transfer")
        self.assertEqual(data["days"][9]["production"]["kind"], "weekend")
        self.assertEqual([plan["edit"]["fields"] for plan in data["plans"]],
                         [{"date": "2026-01-09", "title": "Кино", "details": "", "time": "", "place": ""}])
        self.assertEqual(data["tasks"][0]["title"], "Список подарков")
        self.assertIn(("Борис", "2026-01-09"),
                      [(item["name"], item["date"]) for item in data["birthdays"]])
        self.assertEqual(self.client.get(
            "/api/calendar/?month=2026-13", headers=self.headers,
        ).status_code, 400)
        february = self.client.get("/api/calendar/?month=2026-02", headers=self.headers).json()
        self.assertIn(("Алиса", "2026-02-28"),
                      [(item["name"], item["date"]) for item in february["birthdays"]])
        leap_year = self.client.get("/api/calendar/?month=2028-02", headers=self.headers).json()
        self.assertIn(("Алиса", "2028-02-29"),
                      [(item["name"], item["date"]) for item in leap_year["birthdays"]])
        self.assertFalse(leap_year["production"]["available"])

    def test_seeded_annual_events(self) -> None:
        self.assertEqual(AnnualEvent.objects.filter(kind=AnnualEvent.Kind.BIRTHDAY).count(), 35)
        self.assertEqual(AnnualEvent.objects.filter(kind=AnnualEvent.Kind.ANNIVERSARY).count(), 1)
        for year in (2026, 2027):
            with self.subTest(year=year):
                june = self.client.get(f"/api/calendar/?month={year}-06", headers=self.headers).json()
                self.assertIn(
                    ("Татьяна (Мама Даши)", f"{year}-06-04"),
                    [(item["name"], item["date"]) for item in june["birthdays"]],
                )
                self.assertNotIn("Татьяна (Мама Даши)", [member["name"] for member in june["members"]])
                may = self.client.get(f"/api/calendar/?month={year}-05", headers=self.headers).json()
                self.assertEqual(
                    [(item["name"], item["date"]) for item in may["anniversaries"]],
                    [("Годовщина", f"{year}-05-05")],
                )
                self.assertNotIn("Годовщина", [birthday["name"] for birthday in may["birthdays"]])

    def test_meeting_and_year_review(self) -> None:
        client = Client(enforce_csrf_checks=True)
        url = "/api/meetings/"
        with patch("django.utils.timezone.localdate", return_value=date(2026, 11, 30)):
            self.assertFalse(client.get("/api/review/", headers=self.headers).json()["available"])
            for day, person in (("2026-10-21", self.inactive), ("2026-10-21", self.alice)):
                response = client.post(
                    url, {"date": day, "place": "Парк", "people": person.pk}, headers=self.headers,
                )
                self.assertEqual(response.status_code, 400)
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 31)):
            for day, place in (("2026-10-21", " Парк   Горького "), ("2026-12-31", "парк горького"),
                               ("2025-12-31", "Музей")):
                response = client.post(
                    url, {"date": day, "place": place, "people": self.bob.pk}, headers=self.headers,
                )
                self.assertEqual(response.status_code, 201, response.content)
                self.assertEqual(response.json()["author"], "Алиса")
            review = client.get("/api/review/?year=2026", headers=self.headers).json()
            self.assertEqual(review["total"], 2)
            self.assertEqual(review["places"], [{"name": "Парк Горького", "count": 2}])
            self.assertEqual(review["people"], [{"name": "Борис", "count": 2},
                                                {"name": "Алиса", "count": 2}])
            dec = client.get("/api/calendar/?month=2026-12", headers=self.headers).json()
            self.assertEqual(dec["meetings"][0]["people"], ["Борис"])
            self.assertEqual(dec["days"][30]["production"]["kind"], "transfer")

    def test_member_can_add_task_for_selected_day(self) -> None:
        client = Client(enforce_csrf_checks=True)
        url = "/api/plans/"
        payload = {"date": "2026-12-14", "title": "Заказать подарки", "details": "До вечера", "time": "11:30", "place": "ТЦ"}
        self.assertEqual(client.post(url, payload).status_code, 401)
        self.assertEqual(client.post(
            url, payload, headers={"X-Telegram-Init-Data": signed_data(103)},
        ).status_code, 403)
        self.assertEqual(client.post(
            url, {**payload, "date": "2026-12-32"}, headers=self.headers,
        ).status_code, 400)
        response = client.post(url, payload, headers=self.headers)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["edit"]["fields"], payload)
        month = client.get("/api/calendar/?month=2026-12", headers=self.headers).json()
        self.assertIn(payload, [plan["edit"]["fields"] for plan in month["plans"]])
        self.assertFalse(month["tasks"])

    def test_superuser_admin_and_app_shell(self) -> None:
        client = Client(enforce_csrf_checks=True)
        shell = client.get("/")
        self.assertContains(shell, 'id="day-dialog"')
        self.assertNotContains(shell, "Календарь друзей")
        self.assertContains(shell, "calendar_app/app.js")
        self.assertIn("no-store", shell.headers["Cache-Control"])
        self.assertContains(shell, "calendar_app/launch.js")
        self.assertNotContains(shell, "https://telegram.org/js/")
        url = "/admin/calendar_app/member/"
        self.assertEqual(client.get(url).status_code, 302)
        get_user_model().objects.create_superuser("admin", password="local-test-password")
        client.get("/admin/login/")
        response = client.post("/admin/login/", {
            "username": "admin", "password": "local-test-password",
            "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
        })
        self.assertEqual(response.status_code, 302)
        self.assertContains(client.get(url), "Алиса")
        fixtures = (
            ("member", Member, {"name": "Галя", "telegram_id": 104, "birthday": "2026-01-09"}),
            ("vacation", Vacation, {"member": self.alice.pk, "start": "2026-01-01",
                                     "end": "2026-01-04"}),
            ("dayplan", DayPlan, {"date": "2026-01-09", "title": "Кино"}),
            ("monthtask", MonthTask, {"month": "2026-01-01", "title": "Подарки", "done": "on"}),
            ("meeting", Meeting, {"date": "2026-01-09", "author": self.alice.pk,
                                  "place": "Парк", "people": self.bob.pk}),
        )
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 31)):
            for slug, model, payload in fixtures:
                with self.subTest(model=slug):
                    count = model.objects.count()
                    add_url = f"/admin/calendar_app/{slug}/add/"
                    self.assertEqual(client.get(add_url).status_code, 200)
                    payload["csrfmiddlewaretoken"] = client.cookies["csrftoken"].value
                    response = client.post(add_url, payload)
                    self.assertEqual(response.status_code, 302)
                    self.assertEqual(model.objects.count(), count + 1)
        self.assertEqual(client.get("/api/calendar/").status_code, 401)


    def test_edit_shared_event_and_validate_access(self) -> None:
        plan = DayPlan.objects.create(date="2026-04-12", title="Кино")
        url = f"/api/events/plan/{plan.pk}/"
        payload = {"date": "2026-04-15", "title": "Театр", "details": "", "time": "18:15", "place": "Зал"}
        self.assertEqual(self.client.post(url, payload).status_code, 401)
        self.assertEqual(self.client.post(
            url, payload, HTTP_X_TELEGRAM_INIT_DATA=signed_data(103),
        ).status_code, 403)
        self.assertEqual(self.client.post(url, payload, headers=self.headers).status_code, 200)
        plan.refresh_from_db()
        self.assertEqual(plan.date, date(2026, 4, 15))
        self.assertEqual(plan.title, "Театр")
        self.assertEqual((plan.time.strftime("%H:%M"), plan.place), ("18:15", "Зал"))
        annual = AnnualEvent.objects.get(kind=AnnualEvent.Kind.ANNIVERSARY)
        response = self.client.post(
            f"/api/events/annual/{annual.pk}/",
            {"name": "Годовщина", "month": 2, "day": 30}, headers=self.headers,
        )
        self.assertEqual(response.status_code, 400)
        meeting = Meeting.objects.create(date="2026-01-02", place="Парк", author=self.alice)
        meeting.people.add(self.bob)
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 31)):
            response = self.client.post(
                f"/api/events/meeting/{meeting.pk}/",
                {"date": "2026-01-02", "place": "Музей", "people": self.bob.pk},
                HTTP_X_TELEGRAM_INIT_DATA=signed_data(102),
            )
        self.assertEqual(response.status_code, 200)
        meeting.refresh_from_db()
        self.assertEqual(meeting.author, self.alice)
        self.assertEqual(meeting.place, "Музей")

    def test_exam_schedule(self) -> None:
        december = self.client.get("/api/calendar/?month=2026-12", headers=self.headers).json()
        january = self.client.get("/api/calendar/?month=2027-01", headers=self.headers).json()
        self.assertEqual(len(december["plans"]), 4)
        self.assertEqual(len(january["plans"]), 5)
        self.assertEqual(
            [(p["time"], p["place"], p["title"]) for p in december["plans"] if p["date"] == "2026-12-23"],
            [("10:40", "г-307", "РАСРВ - Курсовая работа"), ("14:20", "Г-201-2", "САИАСРВ - Зачёт")],
        )
        first = january["plans"][0]
        self.assertEqual((first["date"], first["time"], first["place"]), ("2027-01-12", "10:40", "г-307"))
        self.assertFalse(any(p["done"] for p in december["plans"] + january["plans"]))

    def test_bot_confirmation_and_correction(self) -> None:
        new_plans = DayPlan.objects.exclude(pk__in=list(DayPlan.objects.values_list("pk", flat=True)))
        telegram = Mock()
        chat = {"id": 101, "type": "private"}
        message = {"chat": chat, "from": {"id": 101}, "text": "15.12.2026 - В театр"}
        handle_update(telegram, {"update_id": 1, "message": message})
        draft = BotDraft.objects.get()
        self.assertIn("В театр", telegram.send.call_args.args[1])
        self.assertFalse(new_plans.exists())
        callback = {"id": "one", "message": {"chat": chat}, "from": {"id": 101}}
        handle_update(telegram, {"callback_query": {**callback, "data": f"edit:{draft.pk}"}})
        handle_update(telegram, {"callback_query": {**callback, "data": f"save:{draft.pk}"}})
        self.assertFalse(new_plans.exists())
        handle_update(telegram, {"update_id": 2, "message": {**message, "text": "2026-12-16 — Кино"}})
        draft = BotDraft.objects.get(update_id=2)
        confirmation = {"callback_query": {**callback, "data": f"save:{draft.pk}"}}
        other_chat = {"id": 102, "type": "private"}
        handle_update(telegram, {"callback_query": {
            **confirmation["callback_query"], "from": {"id": 102}, "message": {"chat": other_chat},
        }})
        self.assertFalse(new_plans.exists())
        handle_update(telegram, confirmation)
        handle_update(telegram, confirmation)
        self.assertEqual(list(new_plans.values_list("date", "title")), [(date(2026, 12, 16), "Кино")])
        self.assertIsNone(parse_event("30.02.2026 - Ошибка"))
        self.assertIsNone(parse_event("01.03.2026 -   "))

    def test_reminder_offsets_and_no_duplicate_delivery(self) -> None:
        telegram = Mock()
        today = date(2026, 6, 12)
        for day, title in [(12, "Пятница"), (13, "Суббота"), (19, "Следующая пятница")]:
            DayPlan.objects.create(date=date(2026, 6, day), title=title)
        send_reminders(telegram, today)
        send_reminders(telegram, today)
        self.assertEqual(telegram.send.call_count, 6)
        self.assertEqual(set(ReminderDelivery.objects.values_list("days_before", flat=True)), {0, 1, 7})
        self.assertEqual(set(ReminderDelivery.objects.values_list("telegram_id", flat=True)), {101, 102})
        self.assertNotIn("День России", " ".join(call.args[1] for call in telegram.send.call_args_list))

    def test_weekly_digest_contains_only_previous_week_stats(self) -> None:
        telegram = Mock()
        monday = date(2026, 12, 28)
        DayPlan.objects.create(date="2026-12-29", title="Купить подарки")
        DayPlan.objects.create(date="2027-01-04", title="Слишком поздно")
        MonthTask.objects.create(month="2026-12-01", title="Подвести итоги")
        MonthTask.objects.create(month="2027-01-01", title="Разобрать подарки")
        MonthTask.objects.create(month="2027-01-01", title="Выполнено", done=True)
        Vacation.objects.create(member=self.alice, start="2026-12-26", end="2027-01-03")
        meeting = Meeting.objects.create(date="2026-12-21", place="Музей", author=self.alice)
        meeting.people.add(self.bob)
        Meeting.objects.create(date="2026-12-27", place="музей", author=self.alice)
        Meeting.objects.create(date="2026-12-20", place="Вне периода", author=self.bob)
        Meeting.objects.create(date="2026-12-28", place="Встреча текущего понедельника", author=self.bob)
        send_weekly_digest(telegram, monday)
        send_weekly_digest(telegram, monday)
        send_weekly_digest(telegram, monday + timedelta(days=1))
        messages = dict(call.args for call in telegram.send.call_args_list)
        self.assertEqual(telegram.send.call_count, 2)
        self.assertEqual(set(messages), {101, 102})
        for message in messages.values():
            self.assertTrue(message.startswith("Ваша статистика · 21.12–27.12\n"))
            for item in ("Купить подарки", "Подвести итоги", "Разобрать подарки", "Отпуск · Алиса",
                         "Ирина (Бабушка Никиты)", "Слишком поздно", "Календарь на неделю"):
                self.assertNotIn(item, message)
        self.assertIn("Встреч с вашим участием: 2", messages[101])
        self.assertIn("Встреч, записанных вами: 2", messages[101])
        self.assertIn("Разных мест: 1", messages[101])
        self.assertIn("Встреч с вашим участием: 1", messages[102])
        self.assertIn("Встреч, записанных вами: 0", messages[102])


    def test_named_meeting_uses_contacts_from_birthdays(self) -> None:
        guest = AnnualEvent.objects.get(name="Татьяна (Мама Даши)")
        anniversary = AnnualEvent.objects.get(kind=AnnualEvent.Kind.ANNIVERSARY)
        payload = {"date": "2026-12-15", "title": "Кино", "guests": guest.pk}
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 1)):
            month = self.client.get("/api/calendar/", headers=self.headers).json()
            self.assertIn({"id": guest.pk, "name": guest.name}, month["meeting_guests"])
            self.assertNotIn(anniversary.pk, [item["id"] for item in month["meeting_guests"]])
            invalid = self.client.post(
                "/api/meetings/", {**payload, "guests": anniversary.pk}, headers=self.headers,
            )
            self.assertEqual(invalid.status_code, 400)
            response = self.client.post("/api/meetings/", payload, headers=self.headers)
            self.assertEqual(response.status_code, 201, response.content)
            meeting = Meeting.objects.get()
            self.assertEqual(meeting.author, self.alice)
            self.assertEqual(list(meeting.guests.all()), [guest])
            self.assertEqual(response.json()["title"], "Кино")
            self.assertEqual(response.json()["people"], [guest.name])
            review = self.client.get("/api/review/?year=2026", headers=self.headers).json()
            self.assertEqual(review["total"], 0)
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 16)):
            response = self.client.post(
                f"/api/events/meeting/{meeting.pk}/", {**payload, "title": "Ужин"},
                headers={"X-Telegram-Init-Data": signed_data(102)},
            )
            self.assertEqual(response.status_code, 200)
            meeting.refresh_from_db()
            self.assertEqual(meeting.title, "Ужин")
            self.assertEqual(meeting.author, self.alice)
            review = self.client.get("/api/review/?year=2026", headers=self.headers).json()
            self.assertEqual(review["total"], 1)
            self.assertEqual(review["places"], [])
            self.assertIn({"name": guest.name, "count": 1}, review["people"])

    def test_bot_accepts_month_as_word_and_confirms_resolved_date(self) -> None:
        telegram = Mock()
        message = {"chat": {"id": 101, "type": "private"}, "from": {"id": 101}}
        with patch("django.utils.timezone.localdate", return_value=date(2026, 11, 28)):
            handle_update(telegram, {"update_id": 3, "message": {**message, "text": "28 НОЯБРЯ — днд"}})
            self.assertEqual(BotDraft.objects.get(update_id=3).date, date(2026, 11, 28))
            self.assertIn("28.11.2026", telegram.send.call_args.args[1])
            self.assertEqual(parse_event("1 января - План"), (date(2027, 1, 1), "План"))
            self.assertEqual(parse_event("29 февраля - План"), (date(2028, 2, 29), "План"))
            self.assertIsNone(parse_event("31 ноября - План"))

    def test_meeting_stats_2027_returns_full_year_sorted_and_attendees(self) -> None:
        guest = AnnualEvent.objects.get(name="Татьяна (Мама Даши)")
        last = Meeting.objects.create(date="2027-12-31", title="Ужин", author=self.bob)
        first = Meeting.objects.create(date="2027-01-01", title="Кино", author=self.alice)
        first.guests.add(guest)
        first.people.add(self.bob)
        Meeting.objects.create(date="2026-12-31", title="Вне периода", author=self.alice)
        Meeting.objects.create(date="2028-01-01", title="Вне периода", author=self.alice)
        url = "/api/meeting-stats/2027/"
        self.assertEqual(self.client.get(url).status_code, 401)
        response = self.client.get(url, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual([(item["title"], item["date"]) for item in data["meetings"]], [
            (first.title, "2027-01-01"), (last.title, "2027-12-31"),
        ])
        guest_key = f"guest:{guest.pk}"
        self.assertIn({"id": guest_key, "name": guest.name}, data["people"])
        self.assertIn(guest_key, data["meetings"][0]["attendees"])
        self.assertIn(f"member:{self.bob.pk}", data["meetings"][0]["attendees"])
        self.assertNotIn(guest_key, data["meetings"][1]["attendees"])

    def test_meeting_time_contacts_ranking_and_upcoming(self) -> None:
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 30)):
            old = self.client.post("/api/meetings/", {
                "date": "2026-12-15", "title": "Старая встреча", "new_contact": "  Зоя  Петрова ",
            }, headers=self.headers)
            self.assertEqual(old.status_code, 201, old.content)
            upcoming = self.client.post("/api/meetings/", {
                "date": "2027-01-02", "title": "Встреча в январе", "time": "18:30",
                "new_contact": "зоя петрова",
            }, headers=self.headers)
            self.assertEqual(upcoming.status_code, 201, upcoming.content)
            self.assertEqual(upcoming.json()["time"], "18:30")
            self.assertEqual(upcoming.json()["people"], ["Зоя Петрова"])
            self.assertEqual(old.json()["edit"]["fields"]["contacts"], upcoming.json()["edit"]["fields"]["contacts"])
            month = self.client.get("/api/calendar/?month=2026-12", headers=self.headers).json()
            self.assertEqual(month["meeting_options"][0]["name"], "Зоя Петрова")
            event = next(item for item in month["upcoming"] if item["title"] == "Встреча в январе")
            self.assertEqual(event["date"], "2027-01-02")
            self.assertEqual(event["people"], ["Зоя Петрова", self.alice.name])
            self.assertEqual(event["time"], "18:30")
            other = self.client.get("/api/calendar/", HTTP_X_TELEGRAM_INIT_DATA=signed_data(102)).json()
            self.assertNotEqual(other["meeting_options"][0]["name"], "Зоя Петрова")

    def test_year_preview_highlights(self) -> None:
        response = self.client.get("/api/year-highlights/2026/", headers=self.headers)
        days = response.json()["days"]
        self.assertIn("anniversary", days["2026-05-05"])
        self.assertIn("birthday", days["2026-06-04"])
        self.assertIn("off", days["2026-12-31"])

    def test_complete_reopen_and_delete_shared_events(self) -> None:
        plan = DayPlan.objects.create(date="2026-11-30", title="Кино")
        meeting = Meeting.objects.create(date="2026-11-30", title="Ужин", author=self.bob)
        url = f"/api/events/plan/{plan.pk}/"
        payload = {"date": "2026-11-30", "title": "Кино", "details": ""}
        self.assertEqual(self.client.delete(url).status_code, 401)
        self.assertEqual(self.client.delete(
            url, HTTP_X_TELEGRAM_INIT_DATA=signed_data(103),
        ).status_code, 403)
        with patch("django.utils.timezone.localdate", return_value=date(2026, 11, 30)):
            self.assertEqual(self.client.post(url, {**payload, "done": "true"}, headers=self.headers).status_code, 200)
            self.assertEqual(self.client.post(url, payload, headers=self.headers).status_code, 200)
            month = self.client.get("/api/calendar/", headers=self.headers).json()
            self.assertTrue(month["plans"][0]["done"])
            self.assertNotIn("Кино", [item["title"] for item in month["upcoming"]])
            self.assertEqual(self.client.post(url, {**payload, "done": "false"}, headers=self.headers).status_code, 200)
            plan.refresh_from_db()
            self.assertFalse(plan.done)
            completion_url = f"/api/plans/{plan.pk}/completion/"
            self.assertEqual(self.client.post(completion_url, {"done": "true"}).status_code, 401)
            self.assertEqual(self.client.post(completion_url, {}, headers=self.headers).status_code, 400)
            for value, expected in (("true", True), ("false", False)):
                response = self.client.post(completion_url, {"done": value}, headers=self.headers)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {"done": expected})
                plan.refresh_from_db()
                self.assertEqual(plan.done, expected)
                self.assertEqual(plan.title, "Кино")
        annual = AnnualEvent.objects.first()
        self.assertEqual(self.client.delete(
            f"/api/events/annual/{annual.pk}/", headers=self.headers,
        ).status_code, 405)
        self.assertEqual(self.client.delete(url, headers=self.headers).status_code, 200)
        self.assertEqual(self.client.delete(f"/api/events/meeting/{meeting.pk}/", headers=self.headers).status_code, 200)
        self.assertFalse(DayPlan.objects.filter(pk=plan.pk).exists())
        self.assertFalse(Meeting.objects.filter(pk=meeting.pk).exists())

    def test_drawings_are_shared_and_separate_by_period(self) -> None:
        url = "/api/drawings/2026-12/"
        other = {"X-Telegram-Init-Data": signed_data(102)}
        stroke = {"tool": "marker", "color": "#ff453a", "width": 8, "points": [[0, 0], [10000, 10000]]}
        add = {"action": "add", "id": "test-line", "stroke": stroke}
        self.assertEqual(self.client.get(url).status_code, 401)
        response = self.client.post(url, json.dumps(add), content_type="application/json", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.client.get(url, headers=other).json()["strokes"]), 1)
        self.assertEqual(self.client.get("/api/drawings/2026/", headers=other).json()["strokes"], [])
        remove = json.dumps({"action": "remove", "id": "test-line"})
        self.assertEqual(self.client.post(url, remove, content_type="application/json", headers=other).status_code, 409)
        response = self.client.post(url, remove, content_type="application/json", headers=self.headers)
        self.assertEqual(response.json(), {"strokes": [], "revision": 2})
        response = self.client.post(url, json.dumps(add), content_type="application/json", headers=self.headers)
        self.assertEqual(response.json()["revision"], 3)
