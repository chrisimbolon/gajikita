# =============================================================================
# === backend/apps/authentication/urls.py ===
# =============================================================================
from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView

from .sessions import RenewView
from .links import InviteView                                                          # G37-1
from .email_change import EmailConfirmView, MyEmailView                                # G37-2
from .views import ChangePasswordView, MeView, RegisterView

urlpatterns = [
    path("register/", RegisterView.as_view(), name="auth-register"),
    path("login/",     TokenObtainPairView.as_view(), name="auth-login"),
    path("refresh/",   RenewView.as_view(), name="auth-refresh"),                  # G33-4
    path("me/",         MeView.as_view(), name="auth-me"),
    path("password/",   ChangePasswordView.as_view(), name="auth-password"),          # G22-1
    path("invite/",     InviteView.as_view(), name="auth-invite"),                     # G37-1 (public, token)
    path("email/",      MyEmailView.as_view(), name="auth-email"),                     # G37-2 (Akun saya)
    path("email/confirm/", EmailConfirmView.as_view(), name="auth-email-confirm"),     # G37-2 (public, token)
]
