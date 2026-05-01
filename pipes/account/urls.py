from django.urls import path

from .views import AccountView, ActivateView, LoginView, LogoutView, PasswordChangeView, RegisterConfirmView, RegisterView, TokenView


urlpatterns = [
    path("account/", AccountView.as_view(), name="account_detail"),
    path("account/password-change/", PasswordChangeView.as_view(), name="account_password_change"),
    path("account/token/", TokenView.as_view(), name="account_token"),
    path("account/login/", LoginView.as_view(), name="account_login"),
    path("account/logout/", LogoutView.as_view(), name="account_logout"),
    path("account/register/", RegisterView.as_view(), name="account_register"),
    path("account/register/confirm/", RegisterConfirmView.as_view(), name="account_register_confirm"),
    path("account/activate/<uidb64>/<token>/", ActivateView.as_view(), name="account_activate"),
]
