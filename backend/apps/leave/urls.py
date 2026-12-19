"""/api/worker/leave/ — the worker's leave requests (G7)."""
from django.urls import path

from .views import CrewLeaveDecideView, MyLeaveCancelView, MyLeavePreviewView, MyLeaveView

urlpatterns = [
    path("",                    MyLeaveView.as_view(),         name="worker-leave"),
    path("preview/",            MyLeavePreviewView.as_view(),  name="worker-leave-preview"),    # G36-1
    path("<uuid:pk>/cancel/",   MyLeaveCancelView.as_view(),   name="worker-leave-cancel"),
    path("<uuid:pk>/decide/",   CrewLeaveDecideView.as_view(), name="worker-leave-decide"),
]
