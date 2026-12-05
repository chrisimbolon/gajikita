from django.urls import include, path

from apps.payroll.production import ProductionDayView, ProductionDeleteView, ProductionHomeView   # G26-2, G26-3

from apps.attendance.forgot_tap import (ForgotCancelView, ForgotDecideView, ForgotHomeView,      # G25-5b-2
                                        ForgotWithdrawView)

from .views import WorkerLoginView, WorkerPinView

urlpatterns = [
    path("login/", WorkerLoginView.as_view(), name="worker-login"),
    path("production/", ProductionHomeView.as_view(), name="worker-production"),                         # G26-2
    path("production/day/", ProductionDayView.as_view(), name="worker-production-day"),                  # G26-3
    path("production/<uuid:pk>/delete/", ProductionDeleteView.as_view(), name="worker-production-delete"),
    path("overtime/", include("apps.attendance.team_urls")),   # lembur from the phone (G25-1)
    path("forgot/", ForgotHomeView.as_view(), name="worker-forgot"),                                     # G25-5b-2
    path("forgot/<uuid:pk>/withdraw/", ForgotWithdrawView.as_view(), name="worker-forgot-withdraw"),
    path("forgot/<uuid:pk>/decide/", ForgotDecideView.as_view(), name="worker-forgot-decide"),
    path("forgot/<uuid:pk>/cancel/", ForgotCancelView.as_view(), name="worker-forgot-cancel"),
    path("pin/",   WorkerPinView.as_view(),   name="worker-pin"),
    path("leave/", include("apps.leave.urls")),          # cuti / izin from the phone (G7)
]
