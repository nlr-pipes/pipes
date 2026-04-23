from django.urls import path
from .views import AccountView, LoginView, LogoutView, PasswordChangeView, TokenView


urlpatterns = [
    path('account/', AccountView.as_view(), name='account_detail'),
    path('account/password-change/', PasswordChangeView.as_view(), name='account_password_change'),
    path('account/token/', TokenView.as_view(), name='account_token'),
    path('account/login/', LoginView.as_view(), name='account_login'),
    path('account/logout/', LogoutView.as_view(), name='account_logout'),
]
