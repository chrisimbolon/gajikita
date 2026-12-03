from django.urls import include, path

from apps.payroll.production import ProductionDayView, ProductionDeleteView, ProductionHomeView   # G26-2, G26-3

from .views import WorkerLoginView, WorkerPinView

urlpatterns = [
    path("login/", WorkerLoginView.as_view(), name="worker-login"),
    path("production/", ProductionHomeView.as_view(), name="worker-production"),                         # G26-2
    path("production/day/", ProductionDayView.as_view(), name="worker-production-day"),                  # G26-3
    path("production/<uuid:pk>/delete/", ProductionDeleteView.as_view(), name="worker-production-delete"),
    path("overtime/", include("apps.attendance.team_urls")),   # lembur from the phone (G25-1)
    path("pin/",   WorkerPinView.as_view(),   name="worker-pin"),
    path("leave/", include("apps.leave.urls")),          # cuti / izin from the phone (G7)
]
