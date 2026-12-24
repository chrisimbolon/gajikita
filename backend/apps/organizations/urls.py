from django.urls import path

from .access_views import AccessRolesView, AccessRoleView, AccessView                    # G39-1
from .members import MembersView, MemberView
from .views import MyLogoView, MyOrganizationView

urlpatterns = [
    path("mine/", MyOrganizationView.as_view(), name="organization-mine"),
    path("mine/logo/", MyLogoView.as_view(), name="organization-logo"),                     # G33-1
    path("members/", MembersView.as_view(), name="organization-members"),                  # G22-1
    path("members/<uuid:pk>/", MemberView.as_view(), name="organization-member"),
    path("access/", AccessView.as_view(), name="organization-access"),                     # G39-1
    path("access/roles/", AccessRolesView.as_view(), name="organization-access-roles"),
    path("access/roles/<str:key>/", AccessRoleView.as_view(), name="organization-access-role"),
]
