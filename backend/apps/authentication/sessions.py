# =============================================================================
# === backend/apps/authentication/sessions.py ===
# =============================================================================
"""
G33-4 (16 Des 2026) — how a login stays alive: POST /api/auth/refresh/ {refresh} -> {access, refresh}.

An access token works for an hour; with the refresh token the browser gets the next one. Every renewal gives a NEW
refresh token and switches the old one off. Two things the library's own view did not do:

  1. "Keluar dari semua perangkat" (a changed password, a user switched off, a PIN reset) finds tokens in
     OutstandingToken. The new refresh token is recorded there too, or it would survive a password reset.
  2. On a phone with weak signal the answer can get lost, and two tabs can renew at the same moment. The browser then
     still holds the old token. For GRACE seconds that old token may renew once more, but only while the token that
     replaced it is itself still alive: after a sign-out everywhere both are dead, so nothing slips through.

A worker's login lasts WORKER_DAYS from the last use; an office login REFRESH_TOKEN_LIFETIME (7 days).
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.state import token_backend
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.utils import datetime_from_epoch
from rest_framework_simplejwt.views import TokenRefreshView

from .models import CustomUser

WORKER_DAYS = 30                     # workers shouldn't have to log in again every week
GRACE = timedelta(seconds=60)
PREVIOUS = "prev"                    # in a renewed token: the id of the token it replaced
OVER = "Sesi sudah berakhir. Silakan masuk lagi."


class _Replaced(RefreshToken):
    """A refresh token read with every check (signature, age, type) except "is it switched off?"."""
    def check_blacklist(self):
        pass


def new_refresh(user, previous=None):
    """A refresh token for this user, recorded exactly as it is handed out."""
    token = RefreshToken.for_user(user)
    if user.role == CustomUser.Role.EMPLOYEE:
        token.set_exp(lifetime=timedelta(days=WORKER_DAYS))
    if previous:
        token[PREVIOUS] = previous
    OutstandingToken.objects.filter(jti=token["jti"]).update(token=str(token),
                                                            expires_at=datetime_from_epoch(token["exp"]))
    return token


def _replaced_just_now(token):
    alive = OutstandingToken.objects.filter(user_id=token["user_id"], created_at__gte=timezone.now() - GRACE,
                                            blacklistedtoken__isnull=True)
    return any(token_backend.decode(t.token).get(PREVIOUS) == token["jti"] for t in alive)


def renew(raw):
    """-> {"access", "refresh"}. TokenError (401) when the login is over."""
    with transaction.atomic():
        try:
            token, first = RefreshToken(raw), True
        except TokenError:
            token, first = _Replaced(raw), False
            if not _replaced_just_now(token):
                raise TokenError(OVER)
        user = CustomUser.objects.filter(pk=token["user_id"]).first()
        if user is None or not user.is_active:
            raise TokenError(OVER)
        fresh = new_refresh(user, previous=token["jti"])
        if first:
            token.blacklist()
    return {"access": str(fresh.access_token), "refresh": str(fresh)}


class RenewSerializer(serializers.Serializer):
    refresh = serializers.CharField()

    def validate(self, attrs):
        return renew(attrs["refresh"])


class RenewView(TokenRefreshView):
    serializer_class = RenewSerializer
