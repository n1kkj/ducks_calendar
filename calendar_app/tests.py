import hashlib
import hmac
import json
import time
from datetime import date
from unittest.mock import patch
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings

from .models import AnnualEvent, DayPlan, Meeting, Member, MonthTask, Vacation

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
        self.assertEqual(data["plans"], [{"date": "2026-01-09", "title": "Кино", "details": ""}])
        self.assertEqual(data["tasks"][0]["title"], "Список подарков")
        self.assertIn({"name": "Борис", "date": "2026-01-09"}, data["birthdays"])
        self.assertEqual(self.client.get(
            "/api/calendar/?month=2026-13", headers=self.headers,
        ).status_code, 400)
        february = self.client.get("/api/calendar/?month=2026-02", headers=self.headers).json()
        self.assertIn({"name": "Алиса", "date": "2026-02-28"}, february["birthdays"])
        leap_year = self.client.get("/api/calendar/?month=2028-02", headers=self.headers).json()
        self.assertIn({"name": "Алиса", "date": "2028-02-29"}, leap_year["birthdays"])
        self.assertFalse(leap_year["production"]["available"])

    def test_seeded_annual_events(self) -> None:
        self.assertEqual(AnnualEvent.objects.filter(kind=AnnualEvent.Kind.BIRTHDAY).count(), 35)
        self.assertEqual(AnnualEvent.objects.filter(kind=AnnualEvent.Kind.ANNIVERSARY).count(), 1)
        for year in (2026, 2027):
            with self.subTest(year=year):
                june = self.client.get(f"/api/calendar/?month={year}-06", headers=self.headers).json()
                self.assertIn({
                    "name": "Татьяна (Мама Даши)", "date": f"{year}-06-04",
                }, june["birthdays"])
                self.assertNotIn("Татьяна (Мама Даши)", [member["name"] for member in june["members"]])
                may = self.client.get(f"/api/calendar/?month={year}-05", headers=self.headers).json()
                self.assertEqual(may["anniversaries"], [{"name": "Годовщина", "date": f"{year}-05-05"}])
                self.assertNotIn("Годовщина", [birthday["name"] for birthday in may["birthdays"]])

    def test_meeting_and_year_review(self) -> None:
        client = Client(enforce_csrf_checks=True)
        url = "/api/meetings/"
        with patch("django.utils.timezone.localdate", return_value=date(2026, 11, 30)):
            self.assertFalse(client.get("/api/review/", headers=self.headers).json()["available"])
            for day, person in (("2026-12-01", self.bob), ("2026-10-21", self.inactive),
                                ("2026-10-21", self.alice)):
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
        payload = {"date": "2026-12-14", "title": "Заказать подарки", "details": "До вечера"}
        self.assertEqual(client.post(url, payload).status_code, 401)
        self.assertEqual(client.post(
            url, payload, headers={"X-Telegram-Init-Data": signed_data(103)},
        ).status_code, 403)
        self.assertEqual(client.post(
            url, {**payload, "date": "2026-12-32"}, headers=self.headers,
        ).status_code, 400)
        response = client.post(url, payload, headers=self.headers)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), payload)
        month = client.get("/api/calendar/?month=2026-12", headers=self.headers).json()
        self.assertEqual(month["plans"], [payload])
        self.assertFalse(month["tasks"])

    def test_superuser_admin_and_app_shell(self) -> None:
        client = Client(enforce_csrf_checks=True)
        shell = client.get("/")
        self.assertContains(shell, 'id="day-dialog"')
        self.assertNotContains(shell, "Календарь друзей")
        self.assertContains(shell, "calendar_app/app.js")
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
