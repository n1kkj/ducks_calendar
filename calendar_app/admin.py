from django.contrib import admin

from .models import AnnualEvent, DayPlan, Meeting, Member, MonthTask, Vacation


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ("name", "telegram_id", "active", "birthday")
    list_filter = ("active",)
    search_fields = ("name", "=telegram_id")


@admin.register(AnnualEvent)
class AnnualEventAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "day", "month")
    list_filter = ("kind", "month")
    search_fields = ("name",)


@admin.register(Vacation)
class VacationAdmin(admin.ModelAdmin):
    list_display = ("member", "start", "end", "note")
    list_select_related = ("member",)
    date_hierarchy = "start"


@admin.register(DayPlan)
class DayPlanAdmin(admin.ModelAdmin):
    list_display = ("title", "date")
    date_hierarchy = "date"
    search_fields = ("title",)


@admin.register(MonthTask)
class MonthTaskAdmin(admin.ModelAdmin):
    list_display = ("title", "month", "done")
    list_filter = ("done",)
    date_hierarchy = "month"
    search_fields = ("title",)


@admin.register(Meeting)
class MeetingAdmin(admin.ModelAdmin):
    list_display = ("place", "date", "author")
    list_select_related = ("author",)
    date_hierarchy = "date"
    search_fields = ("place",)
    filter_horizontal = ("people",)


admin.site.site_header = "Календарь друзей"
