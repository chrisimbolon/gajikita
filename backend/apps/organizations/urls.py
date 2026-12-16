from django.urls import path

from .members import MembersView, MemberView
from .views import MyLogoView, MyOrganizationView

urlpatterns = [
    path("mine/", MyOrganizationView.as_view(), name="organization-mine"),
    path("mine/logo/", MyLogoView.as_view(), name="organization-logo"),                     # G33-1
    path("members/", MembersView.as_view(), name="organization-members"),                  # G22-1
    path("members/<uuid:pk>/", MemberView.as_view(), name="organization-member"),
]
