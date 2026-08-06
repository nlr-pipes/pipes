import os

from django.urls import path

from .views import (
    AccountView,
    ActivateView,
    CognitoLogoutView,
    CognitoPasswordChangeView,
    CognitoRegisterConfirmView,
    CognitoRegisterView,
    LoginView,
    LogoutView,
    PasswordChangeView,
    RegisterConfirmView,
    RegisterView,
    ApiKeyView,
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


urlpatterns = [
    path("account/", AccountView.as_view(), name="account_detail"),
    path("account/password-change/", _password_change_router, name="account_password_change"),
    path("account/apikey/", ApiKeyView.as_view(), name="account_apikey"),
    path("account/login/", LoginView.as_view(), name="account_login"),
    path("account/logout/", _logout_router, name="account_logout"),
    path("account/register/", _register_router, name="account_register"),
    path("account/register/confirm/", _register_confirm_router, name="account_register_confirm"),
    path("account/activate/<uidb64>/<token>/", ActivateView.as_view(), name="account_activate"),
]
