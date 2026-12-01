"""/api/worker/overtime/ — lembur from the phone (G25-1; G25-1b: rencana lembur + "Ikut lembur"; G25-2: verifikasi)."""
from django.urls import path

from .team_views import (AnswerView, OrderCancelView, OrderCreateView, OrderDetailView, OvertimeHomeView,
                         PlanCreateView, PlanDecideView, PlanDetailView, PlanJoinView, PlanLeaveView, PlanSendView)
from .team_verify import VerifyView                                                     # G25-2
from .team_dl import DLAskView, DLCancelView, DLDecideView, DLWithdrawView              # G25-3b

urlpatterns = [
    path("",                          OvertimeHomeView.as_view(), name="worker-overtime"),
    path("answer/<uuid:pk>/",         AnswerView.as_view(),       name="worker-overtime-answer"),
    path("orders/",                   OrderCreateView.as_view(),  name="worker-overtime-orders"),
    path("orders/<uuid:pk>/",         OrderDetailView.as_view(),  name="worker-overtime-order"),
    path("orders/<uuid:pk>/cancel/",  OrderCancelView.as_view(),  name="worker-overtime-cancel"),
    path("verify/",                   VerifyView.as_view(),       name="worker-overtime-verify"),   # G25-2
    path("dl/",                       DLAskView.as_view(),        name="worker-overtime-dl"),       # G25-3b
    path("dl/<uuid:pk>/withdraw/",    DLWithdrawView.as_view(),   name="worker-overtime-dl-withdraw"),
    path("dl/<uuid:pk>/decide/",      DLDecideView.as_view(),     name="worker-overtime-dl-decide"),
    path("dl/<uuid:pk>/cancel/",      DLCancelView.as_view(),     name="worker-overtime-dl-cancel"),
    # G25-1b
    path("plans/",                    PlanCreateView.as_view(),   name="worker-overtime-plans"),
    path("plans/<uuid:pk>/",          PlanDetailView.as_view(),   name="worker-overtime-plan"),
    path("plans/<uuid:pk>/join/",     PlanJoinView.as_view(),     name="worker-overtime-plan-join"),
    path("plans/<uuid:pk>/leave/",    PlanLeaveView.as_view(),    name="worker-overtime-plan-leave"),
    path("plans/<uuid:pk>/decide/",   PlanDecideView.as_view(),   name="worker-overtime-plan-decide"),
    path("plans/<uuid:pk>/send/",     PlanSendView.as_view(),     name="worker-overtime-plan-send"),
]
