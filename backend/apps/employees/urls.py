from django.urls import include, path

from .views import WorkerLoginView, WorkerPinView

urlpatterns = [
    path("login/", WorkerLoginView.as_view(), name="worker-login"),
    path("overtime/", include("apps.attendance.team_urls")),   # lembur from the phone (G25-1)
    path("pin/",   WorkerPinView.as_view(),   name="worker-pin"),
    path("leave/", include("apps.leave.urls")),          # cuti / izin from the phone (G7)
]
