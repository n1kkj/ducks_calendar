import hashlib
import secrets
from argparse import ArgumentParser

from django.core.management.base import BaseCommand, CommandError

from calendar_app.models import Member


class Command(BaseCommand):
    help = "Выпустить или отозвать персональный ключ виджета Scriptable."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("telegram_id", type=int)
        parser.add_argument("--revoke", action="store_true")

    def handle(self, *args: object, **options: object) -> str:
        members = Member.objects.filter(telegram_id=options["telegram_id"])
        if options["revoke"]:
            if not members.update(widget_key_hash=""):
                raise CommandError("Участник не найден.")
            return "Ключ виджета отозван."
        key = secrets.token_urlsafe(32)
        if not members.filter(active=True).update(widget_key_hash=hashlib.sha256(key.encode()).hexdigest()):
            raise CommandError("Активный участник не найден.")
        return key
