import os

from django.urls import path

from .views import (
    AccountView,
    ActivateView,
    CognitoLogoutView,
    CognitoPasswordChangeView,
    CognitoRegisterConfirmView,
    CognitoRegisterView,
    CognitoForgotPasswordView,
    CognitoResetPasswordConfirmView,
    LoginView,
    LogoutView,
    PasswordChangeView,
    RegisterConfirmView,
    RegisterView,
    PasswordResetView,
    PasswordResetDoneView,
    PasswordResetConfirmView,
    PasswordResetCompleteView,
    ApiKeyView,
    InviteLandingView,
)

# Pre-build view callables once; routing decision is deferred to request time
# so that PIPES_AUTH_BACKEND can be patched in tests without reloading URL conf.
_cognito_password_change_view = CognitoPasswordChangeView.as_view()
_django_password_change_view = PasswordChangeView.as_view()
_cognito_logout_view = CognitoLogoutView.as_view()
_django_logout_view = LogoutView.as_view()
_cognito_register_view = CognitoRegisterView.as_view()
_django_register_view = RegisterView.as_view()
_cognito_register_confirm_view = CognitoRegisterConfirmView.as_view()
_django_register_confirm_view = RegisterConfirmView.as_view()
_cognito_forgot_password_view = CognitoForgotPasswordView.as_view()
_django_password_reset_view = PasswordResetView.as_view()


def _password_change_router(request, *args, **kwargs):
    if os.environ.get("PIPES_AUTH_BACKEND", "DJANGO") == "COGNITO":
        return _cognito_password_change_view(request, *args, **kwargs)
    return _django_password_change_view(request, *args, **kwargs)


def _logout_router(request, *args, **kwargs):
    if os.environ.get("PIPES_AUTH_BACKEND", "DJANGO") == "COGNITO":
        return _cognito_logout_view(request, *args, **kwargs)
    return _django_logout_view(request, *args, **kwargs)


def _register_router(request, *args, **kwargs):
    if os.environ.get("PIPES_AUTH_BACKEND", "DJANGO") == "COGNITO":
        return _cognito_register_view(request, *args, **kwargs)
    return _django_register_view(request, *args, **kwargs)


def _register_confirm_router(request, *args, **kwargs):
    if os.environ.get("PIPES_AUTH_BACKEND", "DJANGO") == "COGNITO":
        return _cognito_register_confirm_view(request, *args, **kwargs)
    return _django_register_confirm_view(request, *args, **kwargs)


def _password_reset_router(request, *args, **kwargs):
    if os.environ.get("PIPES_AUTH_BACKEND", "DJANGO") == "COGNITO":
        return _cognito_forgot_password_view(request, *args, **kwargs)
    return _django_password_reset_view(request, *args, **kwargs)


urlpatterns = [
    path("account/", AccountView.as_view(), name="account_detail"),
    path("account/password-change/", _password_change_router, name="account_password_change"),
    path("account/apikey/", ApiKeyView.as_view(), name="account_apikey"),
    path("account/invite/<str:token>/", InviteLandingView.as_view(), name="account_invite_landing"),
    path("account/login/", LoginView.as_view(), name="account_login"),
    path("account/logout/", _logout_router, name="account_logout"),
    path("account/register/", _register_router, name="account_register"),
    path("account/register/confirm/", _register_confirm_router, name="account_register_confirm"),
    path("account/activate/<uidb64>/<token>/", ActivateView.as_view(), name="account_activate"),
    path("account/password-reset/", _password_reset_router, name="account_password_reset"),
    path("account/password-reset/done/", PasswordResetDoneView.as_view(), name="account_password_reset_done"),
    path(
        "account/password-reset/confirm/<uidb64>/<token>/",
        PasswordResetConfirmView.as_view(),
        name="account_password_reset_confirm",
    ),
    path(
        "account/password-reset/complete/",
        PasswordResetCompleteView.as_view(),
        name="account_password_reset_complete",
    ),
    path(
        "account/password-reset/verify/",
        CognitoResetPasswordConfirmView.as_view(),
        name="account_password_reset_verify",
    ),
]
