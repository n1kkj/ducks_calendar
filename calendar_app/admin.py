from django.contrib import admin
from django.http import HttpRequest

from .models import AnnualEvent, Contact, DayPlan, Meeting, Member, MonthTask, Vacation


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ("name", "telegram_id", "active", "birthday")
    list_filter = ("active",)
    search_fields = ("name", "=telegram_id")


@admin.register(AnnualEvent)
class AnnualEventAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "day", "month", "member")
    list_filter = ("kind", "month")
    search_fields = ("name",)


@admin.register(Vacation)
class VacationAdmin(admin.ModelAdmin):
    list_display = ("member", "start", "end", "note")
    list_select_related = ("member",)
    date_hierarchy = "start"


@admin.register(DayPlan)
class DayPlanAdmin(admin.ModelAdmin):
    list_display = ("title", "date", "time", "place", "done")
    list_filter = ("done",)
    date_hierarchy = "date"
    search_fields = ("title",)


@admin.register(MonthTask)
class MonthTaskAdmin(admin.ModelAdmin):
    list_display = ("title", "month", "done")
    list_filter = ("done",)
    date_hierarchy = "month"
    search_fields = ("title",)


admin.site.register(Contact)


@admin.register(Meeting)
class MeetingAdmin(admin.ModelAdmin):
    list_display = ("label", "place", "date", "time", "author")
    list_select_related = ("author",)

    def get_readonly_fields(self, request: HttpRequest, obj: Meeting | None = None) -> tuple:
        return ("author",) if obj is not None else ()
    date_hierarchy = "date"
    search_fields = ("place",)
    filter_horizontal = ("guests", "contacts", "people")


admin.site.site_header = "Календарь друзей"
