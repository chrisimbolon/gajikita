from django.urls import include, path

from apps.payroll.production import ProductionDayView, ProductionDeleteView, ProductionHomeView   # G26-2, G26-3

from apps.attendance.forgot_tap import (ForgotCancelView, ForgotCheckView, ForgotDecideView,    # G25-5b-2, G27-5
                                        ForgotHomeView, ForgotWithdrawView)

from apps.attendance.late_permit import (LatePermitCancelView, LatePermitDecideView, LatePermitHomeView,   # G25-5b-3
                                         LatePermitWithdrawView)

from apps.attendance.my_days import MyDaysView                                                   # G27-6

from apps.payroll.kasbon import WorkerKasbonDecideView, WorkerKasbonView, WorkerKasbonWithdrawView   # G29-1
from apps.payroll.phone_slip_views import WorkerSlipsView, WorkerSlipView                          # G42

from .views import WorkerLoginView, WorkerPinView

urlpatterns = [
    path("login/", WorkerLoginView.as_view(), name="worker-login"),
    path("production/", ProductionHomeView.as_view(), name="worker-production"),                         # G26-2
    path("production/day/", ProductionDayView.as_view(), name="worker-production-day"),                  # G26-3
    path("production/<uuid:pk>/delete/", ProductionDeleteView.as_view(), name="worker-production-delete"),
    path("overtime/", include("apps.attendance.team_urls")),   # lembur from the phone (G25-1)
    path("forgot/", ForgotHomeView.as_view(), name="worker-forgot"),                                     # G25-5b-2
    path("late-permit/", LatePermitHomeView.as_view(), name="worker-late-permit"),                       # G25-5b-3
    path("late-permit/<uuid:pk>/withdraw/", LatePermitWithdrawView.as_view(), name="worker-late-permit-withdraw"),
    path("late-permit/<uuid:pk>/decide/", LatePermitDecideView.as_view(), name="worker-late-permit-decide"),
    path("late-permit/<uuid:pk>/cancel/", LatePermitCancelView.as_view(), name="worker-late-permit-cancel"),
    path("forgot/check/", ForgotCheckView.as_view(), name="worker-forgot-check"),                        # G27-5
    path("my-days/", MyDaysView.as_view(), name="worker-my-days"),                                       # G27-6
    path("kasbon/", WorkerKasbonView.as_view(), name="worker-kasbon"),                                    # G29-1
    path("slips/", WorkerSlipsView.as_view(), name="worker-slips"),                                       # G42
    path("slips/<uuid:pk>/", WorkerSlipView.as_view(), name="worker-slip"),
    path("kasbon/<uuid:pk>/withdraw/", WorkerKasbonWithdrawView.as_view(), name="worker-kasbon-withdraw"),
    path("kasbon/<uuid:pk>/decide/", WorkerKasbonDecideView.as_view(), name="worker-kasbon-decide"),
    path("forgot/<uuid:pk>/withdraw/", ForgotWithdrawView.as_view(), name="worker-forgot-withdraw"),
    path("forgot/<uuid:pk>/decide/", ForgotDecideView.as_view(), name="worker-forgot-decide"),
    path("forgot/<uuid:pk>/cancel/", ForgotCancelView.as_view(), name="worker-forgot-cancel"),
    path("pin/",   WorkerPinView.as_view(),   name="worker-pin"),
    path("leave/", include("apps.leave.urls")),          # cuti / izin from the phone (G7)
]
