from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor

BIRTHDAYS = (
    ("Татьяна (Мама Даши)", 6, 4),
    ("Женя (Папа Даши)", 3, 20),
    ("Настя (сестра Даши)", 2, 6),
    ("Саша (муж Насти)", 11, 8),
    ("Маша (мама Никиты)", 1, 14),
    ("Настя (сестра Никиты)", 10, 24),
    ("Ваня (брат Никиты)", 1, 18),
    ("Надежда (Бабушка Никиты)", 10, 24),
    ("Ирина (Бабушка Никиты)", 12, 30),
    ("Стас (отец Никиты)", 1, 20),
    ("Ева  (сестра Никиты)", 8, 17),
    ("Даня (брат Никиты)", 1, 17),
    ("Даша (Жена Стаса)", 11, 3),
    ("Вероника", 1, 3),
    ("Илья", 1, 17),
    ("Гриша", 2, 25),
    ("Влад", 3, 6),
    ("Лёня", 4, 14),
    ("Тоша", 5, 14),
    ("Рома", 5, 24),
    ("Даша", 6, 24),
    ("Никита", 7, 11),
    ("Катя", 7, 16),
    ("Арсений", 7, 17),
    ("Булат", 8, 13),
    ("Евгений", 9, 19),
    ("Саша", 10, 1),
    ("Даня", 10, 9),
    ("Алиса", 10, 30),
    ("Костя", 12, 6),
    ("Света", 5, 15),
    ("Вова", 2, 23),
    ("Гасан", 3, 16),
    ("Дима", 10, 28),
    ("Олег", 10, 29),
)
EVENTS = (
    *((name, month, day, "birthday") for name, month, day in BIRTHDAYS),
    ("Годовщина", 5, 5, "anniversary"),
)


def seed_events(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    events = apps.get_model("calendar_app", "AnnualEvent").objects.using(schema_editor.connection.alias)
    for name, month, day, kind in EVENTS:
        events.get_or_create(name=name, month=month, day=day, kind=kind)


def remove_events(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    events = apps.get_model("calendar_app", "AnnualEvent").objects.using(schema_editor.connection.alias)
    for name, month, day, kind in EVENTS:
        events.filter(name=name, month=month, day=day, kind=kind).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("calendar_app", "0002_annualevent_annualevent_unique_annual_event"),
    ]

    operations = [
        migrations.RunPython(seed_events, remove_events),
    ]
