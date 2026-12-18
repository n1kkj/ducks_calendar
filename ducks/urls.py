from django.contrib import admin
from django.urls import path

from calendar_app import views

urlpatterns = [
    path("", views.app, name="mini-app"),
    path("admin/", admin.site.urls),
    path("api/widget/", views.widget, name="widget"),
    path("api/calendar/", views.calendar_month, name="calendar-month"),
    path("api/plans/", views.create_plan, name="create-plan"),
    path("api/plans/<int:pk>/completion/", views.set_plan_completion, name="plan-completion"),
    path("api/meetings/", views.create_meeting, name="create-meeting"),
    path("api/events/<str:kind>/<int:pk>/", views.update_event, name="update-event"),
    path("api/review/", views.year_review, name="year-review"),
    path("api/meeting-stats/2027/", views.meeting_stats_2027, name="meeting-stats-2027"),
    path("api/year-highlights/<int:year>/", views.year_highlights, name="year-highlights"),
    path("api/drawings/<str:period>/", views.calendar_drawing, name="calendar-drawing"),
]
