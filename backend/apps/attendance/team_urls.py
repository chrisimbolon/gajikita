"""/api/worker/overtime/ — lembur from the phone (G25-1): the atasan orders it, each worker answers."""
from django.urls import path

from .team_views import AnswerView, OrderCancelView, OrderCreateView, OrderDetailView, OvertimeHomeView

urlpatterns = [
    path("",                          OvertimeHomeView.as_view(), name="worker-overtime"),
    path("answer/<uuid:pk>/",         AnswerView.as_view(),       name="worker-overtime-answer"),
    path("orders/",                   OrderCreateView.as_view(),  name="worker-overtime-orders"),
    path("orders/<uuid:pk>/",         OrderDetailView.as_view(),  name="worker-overtime-order"),
    path("orders/<uuid:pk>/cancel/",  OrderCancelView.as_view(),  name="worker-overtime-cancel"),
]
