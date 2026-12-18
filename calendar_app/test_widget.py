from datetime import datetime
from io import BytesIO, StringIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.test import TestCase, override_settings
from PIL import Image

from ducks.telegram_api import TelegramClient

from .models import Meeting, Member
from .tasks import update_avatar


@override_settings(SECURE_SSL_REDIRECT=False)
class WidgetTests(TestCase):
    def setUp(self) -> None:
        self.member = Member.objects.create(name="Никита", telegram_id=102)
        self.key = call_command("widget_key", "102", stdout=StringIO())
        self.headers = {"Authorization": f"Bearer {self.key}"}

    def test_widget_access(self) -> None:
        url = "/api/widget/"
        self.assertEqual(self.client.get(url).status_code, 401)
        self.assertEqual(self.client.get(url, headers=self.headers).status_code, 200)
        self.assertEqual(self.client.get("/api/calendar/", headers=self.headers).status_code, 401)
        self.assertEqual(self.client.post(url, headers=self.headers).status_code, 405)
        Member.objects.update(active=False)
        self.assertEqual(self.client.get(url, headers=self.headers).status_code, 401)
        Member.objects.update(active=True)
        key = call_command("widget_key", "102", stdout=StringIO())
        self.assertEqual(self.client.get(url, headers=self.headers).status_code, 401)
        call_command("widget_key", "102", "--revoke", stdout=StringIO())
        self.assertEqual(self.client.get(url, headers={"Authorization": f"Bearer {key}"}).status_code, 401)

    def test_upcoming(self) -> None:
        for day, hour in ((8, None), (7, None), (1, "10:00"), (1, "09:59"), (1, None)):
            Meeting.objects.create(date=f"2027-01-{day:02}", time=hour, author=self.member, title="Кино")
        now = datetime(2027, 1, 1, 10, 0, 30, tzinfo=ZoneInfo("Europe/Moscow"))
        with patch("calendar_app.views.timezone.localtime", return_value=now):
            response = self.client.get("/api/widget/", headers=self.headers)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(response.json()["meetings"], [
            {"title": "Кино", "date": "2027-01-01", "time": ""},
            {"title": "Кино", "date": "2027-01-01", "time": "10:00"},
            {"title": "Кино", "date": "2027-01-07", "time": ""},
        ])

    def test_avatar_upload(self) -> None:
        client = TelegramClient("123:test", "http://telegram-xray:10809")
        with patch("http.client.HTTPSConnection") as connection, patch.object(
            TelegramClient, "from_environment", return_value=client,
        ):
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"ok":true,"result":true}'
            update_avatar.run()
        connection.return_value.set_tunnel.assert_called_once_with("api.telegram.org", 443)
        request = connection.return_value.request.call_args
        self.assertTrue(request.args[1].endswith("/setMyProfilePhoto"))
        body = request.kwargs["body"]
        self.assertIn(b"attach://avatar", body)
        jpeg = body.split(b"image/jpeg\r\n\r\n")[1].rsplit(b"\r\n--", 1)[0]
        with Image.open(BytesIO(jpeg)) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.size, (640, 640))
            image.verify()
