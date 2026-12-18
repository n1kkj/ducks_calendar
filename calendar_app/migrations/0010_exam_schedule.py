from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


SCHEDULE = (
    ("2026-12-23", "10:40", "г-307", "РАСРВ - Курсовая работа"),
    ("2026-12-23", "14:20", "Г-201-2", "САИАСРВ - Зачёт"),
    ("2026-12-24", "10:40", "г-307-1", "ПСА - Зачёт"),
    ("2026-12-28", "10:40", "а-15", "РЯ - Зачёт"),
    ("2027-01-12", "10:40", "г-307", "САТС - Экзамен"),
    ("2027-01-16", "12:40", "в-108-1", "АПСУ - Экзамен"),
    ("2027-01-20", "12:40", "г-307", "РАСРВ - Экзамен"),
    ("2027-01-23", "14:20", "в-108-1", "ПИ - Экзамен"),
    ("2027-01-27", "09:00", "в-108-1", "ЦДПС - Экзамен"),
)


def add_schedule(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    plans = apps.get_model("calendar_app", "DayPlan").objects.using(schema_editor.connection.alias)
    for day, start, room, title in SCHEDULE:
        plans.get_or_create(date=day, title=title, time=start, place=room)


class Migration(migrations.Migration):
    dependencies = [("calendar_app", "0009_dayplan_time_place")]
    operations = [migrations.RunPython(add_schedule, migrations.RunPython.noop)]
