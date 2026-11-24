import os
from unittest.mock import MagicMock, patch
from botocore.exceptions import ClientError

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from pipes.access.models import AccessGroup, AccessInvitation, AccessRole, GroupMembership, InvitationStatus
from pipes.accounts.auth import CognitoAuthBackend
from pipes.accounts.forms import CognitoConfirmationCodeForm, CognitoPasswordChangeForm, RegistrationForm
from pipes.accounts.views import CognitoLogoutView, CognitoPasswordChangeView
from pipes.accounts.tokens import account_activation_token
from pipes.accounts.models import Organization, UserProfile


class EmailSettingsTest(TestCase):
    def test_ses_backend_importable(self):
        import django_ses  # noqa: F401


class AuthBackendsSettingsTest(TestCase):
    def test_pipes_auth_backend_in_authentication_backends(self):
        pipes_backends = [
            "pipes.accounts.auth.InternalAuthBackend",
            "pipes.accounts.auth.CognitoAuthBackend",
        ]
        self.assertTrue(
            any(b in settings.AUTHENTICATION_BACKENDS for b in pipes_backends),
            "Neither InternalAuthBackend nor CognitoAuthBackend found in AUTHENTICATION_BACKENDS",
        )


class CognitoSettingsEnvVarTest(TestCase):
    def tearDown(self):
        from importlib import reload
        from pipes.settings import base as base_settings
        reload(base_settings)

    @patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "COGNITO",
                              "AWS_COGNITO_USER_POOL_ID": "us-east-1_TESTPOOL",
                              "AWS_COGNITO_APP_CLIENT_ID": "testclientid123",
                              "AWS_COGNITO_REGION_NAME": "us-east-1"})
    def test_cognito_settings_loaded_from_env(self):
        # Re-import settings with patched env to verify the values are read
        from importlib import reload
        from pipes.settings import base as base_settings
        reload(base_settings)
        self.assertEqual(base_settings.AWS_COGNITO_USER_POOL_ID, "us-east-1_TESTPOOL")
        self.assertEqual(base_settings.AWS_COGNITO_APP_CLIENT_ID, "testclientid123")
        self.assertEqual(base_settings.AWS_COGNITO_REGION, "us-east-1")


@override_settings(AUTHENTICATION_BACKENDS=["pipes.accounts.auth.InternalAuthBackend"])
class InternalAuthBackendTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="test@example.com",
            email="test@example.com",
            password="testpass123!",
            is_active=True,
        )

    def test_authenticate_with_valid_email_and_password(self):
        user = authenticate(username="test@example.com", password="testpass123!")
        self.assertIsNotNone(user)
        self.assertEqual(user.pk, self.user.pk)

    def test_authenticate_with_wrong_password_returns_none(self):
        user = authenticate(username="test@example.com", password="wrongpassword")
        self.assertIsNone(user)

    def test_authenticate_with_unknown_email_returns_none(self):
        user = authenticate(username="nobody@example.com", password="testpass123!")
        self.assertIsNone(user)

    def test_inactive_user_cannot_authenticate(self):
        self.user.is_active = False
        self.user.save()
        user = authenticate(username="test@example.com", password="testpass123!")
        self.assertIsNone(user)


class TokenGeneratorTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="token@example.com",
            email="token@example.com",
            password="testpass123!",
            is_active=False,
        )

    def test_token_is_valid_for_inactive_user(self):
        token = account_activation_token.make_token(self.user)
        self.assertTrue(account_activation_token.check_token(self.user, token))

    def test_token_is_invalid_after_activation(self):
        token = account_activation_token.make_token(self.user)
        self.user.is_active = True
        self.user.save()
        self.assertFalse(account_activation_token.check_token(self.user, token))

    def test_tampered_token_is_invalid(self):
        token = account_activation_token.make_token(self.user)
        self.assertFalse(account_activation_token.check_token(self.user, token + "x"))


class RegistrationFormTest(TestCase):
    def _valid_data(self, email="new@example.com"):
        return {
            "first_name": "Alice",
            "last_name": "Smith",
            "email": email,
            "organization": "NLR",
            "password1": "StrongPass1!",
            "password2": "StrongPass1!",
            "agree_terms": True,
        }

    def test_valid_form_saves_inactive_user(self):
        form = RegistrationForm(data=self._valid_data())
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertFalse(user.is_active)
        self.assertEqual(user.email, "new@example.com")
        self.assertEqual(user.username, "new@example.com")

    def test_password_mismatch_is_invalid(self):
        data = self._valid_data()
        data["password2"] = "DifferentPass1!"
        form = RegistrationForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)

    def test_duplicate_email_is_invalid(self):
        User.objects.create_user(
            username="existing@example.com",
            email="existing@example.com",
            password="pass",
        )
        form = RegistrationForm(data=self._valid_data(email="existing@example.com"))
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_invalid_email_format_is_invalid(self):
        form = RegistrationForm(data=self._valid_data(email="not-an-email"))
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_weak_password_fails_django_validators(self):
        data = self._valid_data()
        data["password1"] = "password"
        data["password2"] = "password"
        form = RegistrationForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("password1", form.errors)

    def test_valid_form_saves_user_with_name_and_profile(self):
        form = RegistrationForm(data=self._valid_data())
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.first_name, "Alice")
        self.assertEqual(user.last_name, "Smith")
        profile = UserProfile.objects.get(user=user)
        self.assertEqual(profile.organization.name, "NLR")

    def test_valid_form_matches_existing_organization_case_insensitive(self):
        org = Organization.objects.create(name="NLR")
        form = RegistrationForm(data=self._valid_data())
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        profile = UserProfile.objects.get(user=user)
        self.assertEqual(profile.organization.pk, org.pk)
        self.assertEqual(Organization.objects.filter(name__iexact="nlr").count(), 1)

    def test_first_name_required(self):
        data = self._valid_data()
        data["first_name"] = ""
        form = RegistrationForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("first_name", form.errors)

    def test_last_name_required(self):
        data = self._valid_data()
        data["last_name"] = ""
        form = RegistrationForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("last_name", form.errors)

    def test_organization_required(self):
        data = self._valid_data()
        data["organization"] = ""
        form = RegistrationForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("organization", form.errors)

    def test_weak_password1_does_not_cause_password2_error(self):
        data = self._valid_data()
        data["password1"] = "password"   # fails Django validators
        data["password2"] = "password"   # matches password1
        form = RegistrationForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("password1", form.errors)
        self.assertNotIn("password2", form.errors)


@patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "DJANGO"})
class RegisterViewTest(TestCase):
    def setUp(self):
        mail.outbox = []

    def test_get_registration_page_returns_200(self):
        response = self.client.get(reverse("account_register"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Register")

    def test_post_valid_data_creates_inactive_user_and_sends_email(self):
        response = self.client.post(
            reverse("account_register"),
            {
                "first_name": "Alice",
                "last_name": "Smith",
                "email": "newuser@example.com",
                "organization": "NLR",
                "password1": "StrongPass1!",
                "password2": "StrongPass1!",
                "agree_terms": True,
            },
        )
        self.assertRedirects(response, reverse("account_register_confirm"))
        user = User.objects.get(email="newuser@example.com")
        self.assertFalse(user.is_active)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("newuser@example.com", mail.outbox[0].to)
        self.assertIn("/account/activate/", mail.outbox[0].body)

    def test_post_duplicate_email_shows_form_error(self):
        User.objects.create_user(username="dup@example.com", email="dup@example.com", password="pass")
        response = self.client.post(
            reverse("account_register"),
            {
                "first_name": "Alice",
                "last_name": "Smith",
                "email": "dup@example.com",
                "organization": "NLR",
                "password1": "StrongPass1!",
                "password2": "StrongPass1!",
                "agree_terms": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "email",
            "An account with this email address already exists.",
        )


class ActivateViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="activate@example.com",
            email="activate@example.com",
            password="testpass123!",
            is_active=False,
        )
        self.uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        self.token = account_activation_token.make_token(self.user)

    def test_valid_link_activates_user_and_redirects_to_login(self):
        response = self.client.get(
            reverse("account_activate", kwargs={"uidb64": self.uid, "token": self.token})
        )
        self.assertRedirects(response, reverse("account_login"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_invalid_token_shows_error_page(self):
        response = self.client.get(
            reverse("account_activate", kwargs={"uidb64": self.uid, "token": "bad-token"})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "invalid")

    def test_invalid_uid_shows_error_page(self):
        response = self.client.get(
            reverse("account_activate", kwargs={"uidb64": "invalidu==", "token": self.token})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "invalid")

    def test_already_active_user_redirects_to_login(self):
        self.user.is_active = True
        self.user.save()
        response = self.client.get(
            reverse("account_activate", kwargs={"uidb64": self.uid, "token": self.token})
        )
        self.assertRedirects(response, reverse("account_login"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)


@patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "DJANGO"})
class PasswordResetViewTest(TestCase):
    def setUp(self):
        mail.outbox = []
        self.user = User.objects.create_user(
            username="resetme@example.com",
            email="resetme@example.com",
            password="OldPass1!",
            is_active=True,
        )

    def test_get_reset_page_returns_200(self):
        response = self.client.get(reverse("account_password_reset"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Forgot Password")

    def test_valid_email_sends_reset_email_and_redirects_to_done(self):
        response = self.client.post(
            reverse("account_password_reset"), {"email": "resetme@example.com"}
        )
        self.assertRedirects(response, reverse("account_password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("resetme@example.com", mail.outbox[0].to)
        self.assertIn("/account/password-reset/confirm/", mail.outbox[0].body)

    def test_unknown_email_does_not_send_email_but_still_redirects_to_done(self):
        response = self.client.post(
            reverse("account_password_reset"), {"email": "nobody@example.com"}
        )
        self.assertRedirects(response, reverse("account_password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_inactive_user_does_not_receive_email(self):
        self.user.is_active = False
        self.user.save()
        response = self.client.post(
            reverse("account_password_reset"), {"email": "resetme@example.com"}
        )
        self.assertRedirects(response, reverse("account_password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)


@patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "DJANGO"})
class PasswordResetConfirmViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="confirmreset@example.com",
            email="confirmreset@example.com",
            password="OldPass1!",
            is_active=True,
        )
        self.uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        from django.contrib.auth.tokens import default_token_generator

        self.token = default_token_generator.make_token(self.user)

    def test_valid_link_shows_form(self):
        response = self.client.get(
            reverse("account_password_reset_confirm", kwargs={"uidb64": self.uid, "token": self.token}),
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="new_password1"')

    def test_valid_submission_changes_password_and_redirects_to_complete(self):
        get_response = self.client.get(
            reverse("account_password_reset_confirm", kwargs={"uidb64": self.uid, "token": self.token}),
            follow=True,
        )
        post_url = get_response.redirect_chain[-1][0] if get_response.redirect_chain else reverse(
            "account_password_reset_confirm", kwargs={"uidb64": self.uid, "token": self.token}
        )
        response = self.client.post(
            post_url,
            {"new_password1": "BrandNewPass1!", "new_password2": "BrandNewPass1!"},
        )
        self.assertRedirects(response, reverse("account_password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("BrandNewPass1!"))

    def test_invalid_token_shows_invalid_link_message(self):
        response = self.client.get(
            reverse("account_password_reset_confirm", kwargs={"uidb64": self.uid, "token": "bad-token"})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "invalid or has expired")

    def test_mismatched_passwords_shows_form_error(self):
        get_response = self.client.get(
            reverse("account_password_reset_confirm", kwargs={"uidb64": self.uid, "token": self.token}),
            follow=True,
        )
        post_url = get_response.redirect_chain[-1][0] if get_response.redirect_chain else reverse(
            "account_password_reset_confirm", kwargs={"uidb64": self.uid, "token": self.token}
        )
        response = self.client.post(
            post_url,
            {"new_password1": "BrandNewPass1!", "new_password2": "DifferentPass1!"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)


class LoginPageForgotPasswordLinkTest(TestCase):
    def test_login_page_has_forgot_password_link(self):
        response = self.client.get(reverse("account_login"))
        reset_url = reverse("account_password_reset")
        self.assertContains(response, f'href="{reset_url}"')


@patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "DJANGO"})
class RegisterTemplateTest(TestCase):
    def test_register_page_has_email_input(self):
        response = self.client.get(reverse("account_register"))
        self.assertContains(response, 'name="email"')
        self.assertContains(response, 'type="email"')

    def test_register_page_has_first_name_last_name_organization_inputs(self):
        response = self.client.get(reverse("account_register"))
        self.assertContains(response, 'name="first_name"')
        self.assertContains(response, 'name="last_name"')
        self.assertContains(response, 'name="organization"')

    def test_register_page_first_name_appears_before_email(self):
        response = self.client.get(reverse("account_register"))
        content = response.content.decode()
        self.assertLess(content.index('name="first_name"'), content.index('name="email"'))

    def test_register_page_all_labels_have_required_indicator(self):
        response = self.client.get(reverse("account_register"))
        content = response.content.decode()
        # Every label for a form field should have a * marker
        for field in ["first_name", "last_name", "email", "organization", "password1", "password2"]:
            label_pos = content.index(f'id="id_{field}"')
            # The * span should appear somewhere before the input
            snippet = content[:label_pos]
            self.assertIn('*', snippet, f"No required indicator found for {field}")

    def test_login_page_shows_email_label_not_username(self):
        response = self.client.get(reverse("account_login"))
        self.assertContains(response, "Email")
        self.assertNotContains(response, ">Username<")


class LoginViewTest(TestCase):
    def test_inactive_user_login_is_rejected(self):
        User.objects.create_user(
            username="inactive@example.com",
            email="inactive@example.com",
            password="StrongPass1!",
            is_active=False,
        )
        response = self.client.post(
            reverse("account_login"),
            {"username": "inactive@example.com", "password": "StrongPass1!"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_wrong_password_shows_text_danger_not_alert_danger(self):
        User.objects.create_user(
            username="user@example.com",
            email="user@example.com",
            password="StrongPass1!",
            is_active=True,
        )
        response = self.client.post(
            reverse("account_login"),
            {"username": "user@example.com", "password": "wrongpassword"},
        )
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("text-danger", content)
        self.assertNotIn("alert-danger", content)

    def test_unknown_email_shows_text_danger_not_alert_danger(self):
        response = self.client.post(
            reverse("account_login"),
            {"username": "nobody@example.com", "password": "irrelevant"},
        )
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("text-danger", content)
        self.assertNotIn("alert-danger", content)


class NavRegisterLinkTest(TestCase):
    def test_register_nav_link_points_to_register_url(self):
        response = self.client.get(reverse("home"))
        content = response.content.decode()
        register_url = reverse("account_register")
        self.assertIn(f'href="{register_url}"', content)


class AccountViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="profile@example.com",
            email="profile@example.com",
            password="StrongPass1!",
            first_name="Alice",
            last_name="Smith",
            is_active=True,
        )
        org = Organization.objects.create(name="NLR Energy")
        UserProfile.objects.create(user=self.user, organization=org)
        self.client.force_login(self.user)

    def test_profile_page_returns_200(self):
        response = self.client.get(reverse("account_detail"))
        self.assertEqual(response.status_code, 200)

    def test_profile_page_shows_full_name(self):
        response = self.client.get(reverse("account_detail"))
        self.assertContains(response, "Alice Smith")

    def test_profile_page_shows_email(self):
        response = self.client.get(reverse("account_detail"))
        self.assertContains(response, "profile@example.com")

    def test_profile_page_shows_organization_name(self):
        response = self.client.get(reverse("account_detail"))
        self.assertContains(response, "NLR Energy")

    def test_profile_page_shows_username(self):
        response = self.client.get(reverse("account_detail"))
        self.assertContains(response, "profile@example.com")

    def test_profile_page_context_has_profile(self):
        response = self.client.get(reverse("account_detail"))
        self.assertIn("profile", response.context)

    def test_profile_page_context_has_organization(self):
        response = self.client.get(reverse("account_detail"))
        self.assertIn("organization", response.context)
        self.assertEqual(response.context["organization"].name, "NLR Energy")

    def test_profile_page_redirects_unauthenticated_user(self):
        self.client.logout()
        response = self.client.get(reverse("account_detail"))
        self.assertEqual(response.status_code, 302)


@patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "DJANGO"})
class PasswordChangeViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="changer@example.com",
            email="changer@example.com",
            password="OldPass1!",
            is_active=True,
        )
        org = Organization.objects.create(name="Test Org")
        UserProfile.objects.create(user=self.user, organization=org)
        self.client.force_login(self.user)

    def test_password_change_page_returns_200(self):
        response = self.client.get(reverse("account_password_change"))
        self.assertEqual(response.status_code, 200)

    def test_unauthenticated_user_is_redirected(self):
        self.client.logout()
        response = self.client.get(reverse("account_password_change"))
        self.assertEqual(response.status_code, 302)

    def test_valid_password_change_redirects_back_to_page(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.assertRedirects(response, reverse("account_password_change"))

    def test_valid_password_change_updates_password(self):
        self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("NewPass2@"))

    def test_valid_password_change_keeps_user_logged_in(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.wsgi_request.user.is_authenticated)
        self.assertEqual(response.wsgi_request.user.pk, self.user.pk)

    def test_wrong_old_password_shows_form_error(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "WrongOldPass!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "old_password",
            "Your old password was entered incorrectly. Please enter it again.",
        )

    def test_mismatched_new_passwords_show_form_error(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "DifferentPass3#",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "new_password2",
            "The two password fields didn’t match.",
        )

    def test_weak_new_password_is_rejected(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "password",
                "new_password2": "password",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("new_password2", response.context["form"].errors)

    def test_success_message_appears_after_change(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
            follow=True,
        )
        messages = list(response.context["messages"])
        self.assertTrue(any("success" in str(m.tags) for m in messages))

    def test_password_change_page_has_old_password_field(self):
        response = self.client.get(reverse("account_password_change"))
        self.assertContains(response, 'name="old_password"')

    def test_password_change_page_has_new_password_fields(self):
        response = self.client.get(reverse("account_password_change"))
        self.assertContains(response, 'name="new_password1"')
        self.assertContains(response, 'name="new_password2"')


@override_settings(AWS_COGNITO_APP_CLIENT_ID="test-client-id", AWS_COGNITO_REGION_NAME="us-east-1", AWS_COGNITO_REGION="us-east-1")
class CognitoAuthBackendTest(TestCase):
    def setUp(self):
        self.backend = CognitoAuthBackend()
        self.request = MagicMock()
        self.request.session = {}

    @patch("pipes.accounts.auth.boto3.client")
    def test_successful_login_returns_user(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.initiate_auth.return_value = {
            "AuthenticationResult": {
                "AccessToken": "test-access-token",
                "IdToken": "test-id-token",
                "RefreshToken": "test-refresh-token",
            }
        }
        user = User.objects.create_user(
            username="cognito@example.com",
            email="cognito@example.com",
            is_active=True,
        )
        user.set_unusable_password()
        user.save()
        result = self.backend.authenticate(
            self.request, username="cognito@example.com", password="Password1!"
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.pk, user.pk)

    @patch("pipes.accounts.auth.boto3.client")
    def test_successful_login_stores_access_token_in_session(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.initiate_auth.return_value = {
            "AuthenticationResult": {"AccessToken": "test-access-token"}
        }
        User.objects.create_user(
            username="cognito@example.com", email="cognito@example.com", is_active=True
        )
        self.backend.authenticate(
            self.request, username="cognito@example.com", password="Password1!"
        )
        self.assertEqual(self.request.session["_cognito_access_token"], "test-access-token")

    @patch("pipes.accounts.auth.boto3.client")
    def test_unknown_user_is_auto_provisioned(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.initiate_auth.return_value = {
            "AuthenticationResult": {"AccessToken": "test-access-token"}
        }
        self.assertFalse(User.objects.filter(email="new@example.com").exists())
        result = self.backend.authenticate(
            self.request, username="new@example.com", password="Password1!"
        )
        self.assertIsNotNone(result)
        user = User.objects.get(email="new@example.com")
        self.assertTrue(user.is_active)
        self.assertFalse(user.has_usable_password())

    @patch("pipes.accounts.auth.boto3.client")
    def test_wrong_password_returns_none(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.initiate_auth.side_effect = ClientError(
            {"Error": {"Code": "NotAuthorizedException", "Message": "Incorrect username or password."}},
            "InitiateAuth",
        )
        result = self.backend.authenticate(
            self.request, username="cognito@example.com", password="WrongPass!"
        )
        self.assertIsNone(result)

    @patch("pipes.accounts.auth.boto3.client")
    def test_cognito_error_returns_none(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.initiate_auth.side_effect = ClientError(
            {"Error": {"Code": "UserNotFoundException", "Message": "User does not exist."}},
            "InitiateAuth",
        )
        result = self.backend.authenticate(
            self.request, username="nobody@example.com", password="Password1!"
        )
        self.assertIsNone(result)

    def test_get_user_returns_existing_user(self):
        user = User.objects.create_user(
            username="getuser@example.com", email="getuser@example.com"
        )
        result = self.backend.get_user(user.pk)
        self.assertEqual(result.pk, user.pk)

    def test_get_user_returns_none_for_missing_pk(self):
        result = self.backend.get_user(99999)
        self.assertIsNone(result)


class CognitoPasswordChangeFormTest(TestCase):
    def _valid_data(self):
        return {
            "old_password": "OldPass1!",
            "new_password1": "NewPass2@",
            "new_password2": "NewPass2@",
        }

    def test_valid_form_is_valid(self):
        form = CognitoPasswordChangeForm(data=self._valid_data())
        self.assertTrue(form.is_valid(), form.errors)

    def test_mismatched_passwords_invalid(self):
        data = self._valid_data()
        data["new_password2"] = "DifferentPass3#"
        form = CognitoPasswordChangeForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("new_password2", form.errors)

    def test_missing_old_password_invalid(self):
        data = self._valid_data()
        data["old_password"] = ""
        form = CognitoPasswordChangeForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("old_password", form.errors)


@patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "COGNITO"})
class CognitoPasswordChangeViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="cogpwchange@example.com",
            email="cogpwchange@example.com",
            is_active=True,
        )
        self.user.set_unusable_password()
        self.user.save()
        self.client.force_login(self.user)
        session = self.client.session
        session["_cognito_access_token"] = "valid-access-token"
        session.save()

    @patch("pipes.accounts.views.cognito.PasswordChangeView.boto3.client")
    def test_valid_post_redirects_to_password_change(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.change_password.return_value = {}
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.assertRedirects(response, reverse("account_password_change"))

    @patch("pipes.accounts.views.cognito.PasswordChangeView.boto3.client")
    def test_valid_post_shows_success_message(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.change_password.return_value = {}
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
            follow=True,
        )
        msgs = list(response.context["messages"])
        self.assertTrue(any("success" in str(m.tags) for m in msgs))

    @patch("pipes.accounts.views.cognito.PasswordChangeView.boto3.client")
    def test_wrong_old_password_shows_form_error(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.change_password.side_effect = ClientError(
            {"Error": {"Code": "NotAuthorizedException", "Message": "Incorrect username or password."}},
            "ChangePassword",
        )
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "WrongOldPass!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "old_password",
            "Incorrect password, or your session has expired — please log out and log in again.",
        )

    @patch("pipes.accounts.views.cognito.PasswordChangeView.boto3.client")
    def test_other_cognito_error_shows_generic_form_error(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.change_password.side_effect = ClientError(
            {"Error": {"Code": "InternalErrorException", "Message": "Internal error."}},
            "ChangePassword",
        )
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("__all__", response.context["form"].errors)

    @patch("pipes.accounts.views.cognito.PasswordChangeView.boto3.client")
    def test_missing_session_token_shows_form_error(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.change_password.side_effect = ClientError(
            {"Error": {"Code": "NotAuthorizedException", "Message": "Invalid access token."}},
            "ChangePassword",
        )
        # Remove the access token from session
        session = self.client.session
        del session["_cognito_access_token"]
        session.save()
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "OldPass1!",
                "new_password1": "NewPass2@",
                "new_password2": "NewPass2@",
            },
        )
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertTrue(form.errors)

    def test_unauthenticated_user_is_redirected(self):
        self.client.logout()
        response = self.client.get(reverse("account_password_change"))
        self.assertEqual(response.status_code, 302)


@patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "COGNITO"})
class CognitoLogoutViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="coglogout@example.com",
            email="coglogout@example.com",
            is_active=True,
        )
        self.user.set_unusable_password()
        self.user.save()
        self.client.force_login(self.user)
        session = self.client.session
        session["_cognito_access_token"] = "valid-access-token"
        session.save()

    @patch("pipes.accounts.views.cognito.LogoutView.boto3.client")
    def test_logout_calls_global_sign_out(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        self.client.post(reverse("account_logout"))
        mock_cognito.global_sign_out.assert_called_once_with(AccessToken="valid-access-token")

    @patch("pipes.accounts.views.cognito.LogoutView.boto3.client")
    def test_logout_clears_django_session_even_if_cognito_fails(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.global_sign_out.side_effect = ClientError(
            {"Error": {"Code": "NotAuthorizedException", "Message": "Token expired."}},
            "GlobalSignOut",
        )
        response = self.client.post(reverse("account_logout"))
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    @patch("pipes.accounts.views.cognito.LogoutView.boto3.client")
    def test_logout_without_token_does_not_call_cognito(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        session = self.client.session
        del session["_cognito_access_token"]
        session.save()
        self.client.post(reverse("account_logout"))
        mock_cognito.global_sign_out.assert_not_called()


@patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "COGNITO"})
@override_settings(
    AWS_COGNITO_USER_POOL_ID="us-east-1_TESTPOOL",
    AWS_COGNITO_APP_CLIENT_ID="test-client-id",
    AWS_COGNITO_REGION="us-east-1",
)
class CognitoRegisterViewTest(TestCase):
    def _valid_post_data(self, email="newuser@example.com"):
        return {
            "first_name": "Alice",
            "last_name": "Smith",
            "email": email,
            "organization": "NLR",
            "password1": "StrongPass1!",
            "password2": "StrongPass1!",
            "agree_terms": True,
        }

    def test_get_register_page_returns_200(self):
        response = self.client.get(reverse("account_register"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Register")

    @patch("pipes.accounts.views.cognito.RegisterView.boto3.client")
    def test_valid_registration_calls_sign_up(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.sign_up.return_value = {}

        self.client.post(reverse("account_register"), self._valid_post_data())

        mock_cognito.sign_up.assert_called_once()
        call_kwargs = mock_cognito.sign_up.call_args[1]
        self.assertEqual(call_kwargs["Username"], "newuser@example.com")
        self.assertEqual(call_kwargs["ClientId"], "test-client-id")

    @patch("pipes.accounts.views.cognito.RegisterView.boto3.client")
    def test_valid_registration_stores_pending_in_session(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.sign_up.return_value = {}

        self.client.post(reverse("account_register"), self._valid_post_data())

        session = self.client.session
        pending = session["_cognito_pending_registration"]
        self.assertEqual(pending["email"], "newuser@example.com")
        self.assertEqual(pending["first_name"], "Alice")
        self.assertEqual(pending["organization"], "NLR")

    @patch("pipes.accounts.views.cognito.RegisterView.boto3.client")
    def test_valid_registration_does_not_create_django_user_yet(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.sign_up.return_value = {}

        self.client.post(reverse("account_register"), self._valid_post_data())

        self.assertFalse(User.objects.filter(email="newuser@example.com").exists())

    @patch("pipes.accounts.views.cognito.RegisterView.boto3.client")
    def test_valid_registration_redirects_to_confirm(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.sign_up.return_value = {}

        response = self.client.post(reverse("account_register"), self._valid_post_data())

        self.assertRedirects(response, reverse("account_register_confirm"))

    @patch("pipes.accounts.views.cognito.RegisterView.boto3.client")
    def test_duplicate_cognito_user_shows_email_error(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.sign_up.side_effect = ClientError(
            {"Error": {"Code": "UsernameExistsException", "Message": "User already exists."}},
            "SignUp",
        )

        response = self.client.post(reverse("account_register"), self._valid_post_data())

        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "email", "This email is already registered.")
        self.assertFalse(User.objects.filter(email="newuser@example.com").exists())

    @patch("pipes.accounts.views.cognito.RegisterView.boto3.client")
    def test_cognito_error_shows_error_message(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.sign_up.side_effect = ClientError(
            {"Error": {"Code": "InternalErrorException", "Message": "Internal error."}},
            "SignUp",
        )

        response = self.client.post(reverse("account_register"), self._valid_post_data())

        self.assertEqual(response.status_code, 200)
        self.assertIn("__all__", response.context["form"].errors)

    @patch("pipes.accounts.views.cognito.RegisterView.boto3.client")
    def test_duplicate_django_email_shows_email_error_without_calling_cognito(self, mock_boto_client):
        User.objects.create_user(
            username="dup@example.com", email="dup@example.com", password="pass"
        )
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito

        response = self.client.post(
            reverse("account_register"), self._valid_post_data(email="dup@example.com")
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"],
            "email",
            "An account with this email address already exists.",
        )
        mock_cognito.sign_up.assert_not_called()

    def test_get_register_page_prefills_from_invite_session(self):
        AccessInvitation.objects.create(
            email="invitee@example.com",
            first_name="Ivy",
            last_name="Vite",
            organization="Invitee Org",
            token="cognito-prefill-tok",
        )
        self.client.get(reverse("account_invite_landing", args=["cognito-prefill-tok"]))

        response = self.client.get(reverse("account_register"))

        self.assertEqual(response.context["form"].initial["email"], "invitee@example.com")
        self.assertEqual(response.context["form"].initial["first_name"], "Ivy")
        self.assertEqual(response.context["form"].initial["last_name"], "Vite")
        self.assertEqual(response.context["form"].initial["organization"], "Invitee Org")

    @patch("pipes.accounts.views.cognito.RegisterView.boto3.client")
    def test_valid_registration_pops_invite_prefill_from_session(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.sign_up.return_value = {}

        session = self.client.session
        session["_invite_prefill"] = {"email": "newuser@example.com"}
        session.save()

        self.client.post(reverse("account_register"), self._valid_post_data())

        self.assertNotIn("_invite_prefill", self.client.session)


@patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "COGNITO"})
@override_settings(
    AWS_COGNITO_USER_POOL_ID="us-east-1_TESTPOOL",
    AWS_COGNITO_APP_CLIENT_ID="test-client-id",
    AWS_COGNITO_REGION="us-east-1",
)
class CognitoRegisterConfirmViewTest(TestCase):
    def setUp(self):
        session = self.client.session
        session["_cognito_pending_registration"] = {
            "email": "newuser@example.com",
            "first_name": "Alice",
            "last_name": "Smith",
            "organization": "NLR",
        }
        session.save()

    def test_get_confirm_page_returns_200(self):
        response = self.client.get(reverse("account_register_confirm"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Verify Your Email")
        self.assertContains(response, "newuser@example.com")

    def test_get_confirm_page_without_pending_redirects_to_register(self):
        session = self.client.session
        del session["_cognito_pending_registration"]
        session.save()
        response = self.client.get(reverse("account_register_confirm"))
        self.assertRedirects(response, reverse("account_register"))

    @patch("pipes.accounts.views.cognito.RegisterConfirmView.boto3.client")
    def test_valid_code_creates_active_django_user(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_sign_up.return_value = {}

        self.client.post(reverse("account_register_confirm"), {"code": "123456"})

        user = User.objects.get(email="newuser@example.com")
        self.assertTrue(user.is_active)
        self.assertFalse(user.has_usable_password())

    @patch("pipes.accounts.views.cognito.RegisterConfirmView.boto3.client")
    def test_valid_code_creates_user_profile(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_sign_up.return_value = {}

        self.client.post(reverse("account_register_confirm"), {"code": "123456"})

        user = User.objects.get(email="newuser@example.com")
        profile = UserProfile.objects.get(user=user)
        self.assertEqual(profile.organization.name, "NLR")

    @patch("pipes.accounts.views.cognito.RegisterConfirmView.boto3.client")
    def test_valid_code_redirects_to_login(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_sign_up.return_value = {}

        response = self.client.post(reverse("account_register_confirm"), {"code": "123456"})

        self.assertRedirects(response, reverse("account_login"))

    @patch("pipes.accounts.views.cognito.RegisterConfirmView.boto3.client")
    def test_valid_code_clears_pending_session(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_sign_up.return_value = {}

        self.client.post(reverse("account_register_confirm"), {"code": "123456"})

        self.assertNotIn("_cognito_pending_registration", self.client.session)

    @patch("pipes.accounts.views.cognito.RegisterConfirmView.boto3.client")
    def test_wrong_code_shows_error(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_sign_up.side_effect = ClientError(
            {"Error": {"Code": "CodeMismatchException", "Message": "Invalid verification code."}},
            "ConfirmSignUp",
        )

        response = self.client.post(reverse("account_register_confirm"), {"code": "000000"})

        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "code", "Invalid verification code.")
        self.assertFalse(User.objects.filter(email="newuser@example.com").exists())

    @patch("pipes.accounts.views.cognito.RegisterConfirmView.boto3.client")
    def test_expired_code_shows_error(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_sign_up.side_effect = ClientError(
            {"Error": {"Code": "ExpiredCodeException", "Message": "Your confirmation code has expired."}},
            "ConfirmSignUp",
        )

        response = self.client.post(reverse("account_register_confirm"), {"code": "123456"})

        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "code", "Your confirmation code has expired.")

    @patch("pipes.accounts.views.cognito.RegisterConfirmView.boto3.client")
    def test_resend_code_calls_resend_confirmation_code(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.resend_confirmation_code.return_value = {}

        response = self.client.post(reverse("account_register_confirm"), {"resend": "1"})

        mock_cognito.resend_confirmation_code.assert_called_once()
        call_kwargs = mock_cognito.resend_confirmation_code.call_args[1]
        self.assertEqual(call_kwargs["Username"], "newuser@example.com")
        self.assertRedirects(response, reverse("account_register_confirm"))


@patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "COGNITO"})
class CognitoForgotPasswordViewTest(TestCase):
    def test_get_reset_page_returns_200(self):
        response = self.client.get(reverse("account_password_reset"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Forgot Password")

    @patch("pipes.accounts.views.cognito.ForgotPasswordView.boto3.client")
    def test_valid_post_calls_forgot_password_and_redirects_to_verify(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.forgot_password.return_value = {}

        response = self.client.post(reverse("account_password_reset"), {"email": "cogreset@example.com"})

        mock_cognito.forgot_password.assert_called_once()
        call_kwargs = mock_cognito.forgot_password.call_args[1]
        self.assertEqual(call_kwargs["Username"], "cogreset@example.com")
        self.assertRedirects(response, reverse("account_password_reset_verify"))

    @patch("pipes.accounts.views.cognito.ForgotPasswordView.boto3.client")
    def test_valid_post_stores_email_in_session(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.forgot_password.return_value = {}

        self.client.post(reverse("account_password_reset"), {"email": "cogreset@example.com"})

        self.assertEqual(self.client.session["_cognito_password_reset_email"], "cogreset@example.com")

    @patch("pipes.accounts.views.cognito.ForgotPasswordView.boto3.client")
    def test_unknown_user_does_not_reveal_error_and_still_redirects(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.forgot_password.side_effect = ClientError(
            {"Error": {"Code": "UserNotFoundException", "Message": "User does not exist."}},
            "ForgotPassword",
        )

        response = self.client.post(reverse("account_password_reset"), {"email": "nobody@example.com"})

        self.assertRedirects(response, reverse("account_password_reset_verify"))


class CognitoResetPasswordConfirmViewTest(TestCase):
    def setUp(self):
        session = self.client.session
        session["_cognito_password_reset_email"] = "cogreset@example.com"
        session.save()

    def test_get_confirm_page_returns_200(self):
        response = self.client.get(reverse("account_password_reset_verify"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cogreset@example.com")

    def test_get_confirm_page_without_pending_redirects_to_reset(self):
        session = self.client.session
        del session["_cognito_password_reset_email"]
        session.save()
        response = self.client.get(reverse("account_password_reset_verify"))
        self.assertRedirects(response, reverse("account_password_reset"))

    @patch("pipes.accounts.views.cognito.ResetPasswordConfirmView.boto3.client")
    def test_valid_code_calls_confirm_forgot_password_and_redirects_to_login(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_forgot_password.return_value = {}

        response = self.client.post(
            reverse("account_password_reset_verify"),
            {"code": "123456", "new_password1": "NewPass2@", "new_password2": "NewPass2@"},
        )

        mock_cognito.confirm_forgot_password.assert_called_once()
        call_kwargs = mock_cognito.confirm_forgot_password.call_args[1]
        self.assertEqual(call_kwargs["Username"], "cogreset@example.com")
        self.assertEqual(call_kwargs["ConfirmationCode"], "123456")
        self.assertEqual(call_kwargs["Password"], "NewPass2@")
        self.assertRedirects(response, reverse("account_login"))

    @patch("pipes.accounts.views.cognito.ResetPasswordConfirmView.boto3.client")
    def test_valid_code_clears_pending_session(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_forgot_password.return_value = {}

        self.client.post(
            reverse("account_password_reset_verify"),
            {"code": "123456", "new_password1": "NewPass2@", "new_password2": "NewPass2@"},
        )

        self.assertNotIn("_cognito_password_reset_email", self.client.session)

    @patch("pipes.accounts.views.cognito.ResetPasswordConfirmView.boto3.client")
    def test_wrong_code_shows_error(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_forgot_password.side_effect = ClientError(
            {"Error": {"Code": "CodeMismatchException", "Message": "Invalid verification code."}},
            "ConfirmForgotPassword",
        )

        response = self.client.post(
            reverse("account_password_reset_verify"),
            {"code": "000000", "new_password1": "NewPass2@", "new_password2": "NewPass2@"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "code", "Invalid verification code.")

    @patch("pipes.accounts.views.cognito.ResetPasswordConfirmView.boto3.client")
    def test_expired_code_shows_error(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_forgot_password.side_effect = ClientError(
            {"Error": {"Code": "ExpiredCodeException", "Message": "Your confirmation code has expired."}},
            "ConfirmForgotPassword",
        )

        response = self.client.post(
            reverse("account_password_reset_verify"),
            {"code": "123456", "new_password1": "NewPass2@", "new_password2": "NewPass2@"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "code", "Your confirmation code has expired.")

    @patch("pipes.accounts.views.cognito.ResetPasswordConfirmView.boto3.client")
    def test_invalid_password_shows_error(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_forgot_password.side_effect = ClientError(
            {"Error": {"Code": "InvalidPasswordException", "Message": "Password does not conform to policy."}},
            "ConfirmForgotPassword",
        )

        response = self.client.post(
            reverse("account_password_reset_verify"),
            {"code": "123456", "new_password1": "weak", "new_password2": "weak"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFormError(response.context["form"], "new_password1", "Password does not conform to policy.")

    def test_mismatched_new_passwords_shows_form_error(self):
        response = self.client.post(
            reverse("account_password_reset_verify"),
            {"code": "123456", "new_password1": "NewPass2@", "new_password2": "DifferentPass1!"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"], "new_password2", "The two password fields didn't match."
        )

    @patch("pipes.accounts.views.cognito.ResetPasswordConfirmView.boto3.client")
    def test_resend_code_calls_forgot_password(self, mock_boto_client):
        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.forgot_password.return_value = {}

        response = self.client.post(reverse("account_password_reset_verify"), {"resend": "1"})

        mock_cognito.forgot_password.assert_called_once()
        call_kwargs = mock_cognito.forgot_password.call_args[1]
        self.assertEqual(call_kwargs["Username"], "cogreset@example.com")
        self.assertRedirects(response, reverse("account_password_reset_verify"))


class ActivateViewInvitationTest(TestCase):
    def test_activation_applies_pending_invitation(self):
        role = AccessRole.objects.create(name="Contributor", level=2)
        group = AccessGroup.objects.create(name="G")
        user = User.objects.create_user(
            username="inv@x.com", email="inv@x.com", password="pw", is_active=False,
        )
        AccessInvitation.objects.create(
            email="inv@x.com", token="tk", group=group, role=role, status=InvitationStatus.SENT,
        )
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = account_activation_token.make_token(user)
        self.client.get(reverse("account_activate", args=[uid, token]))
        self.assertTrue(GroupMembership.objects.filter(user=user, group=group).exists())


@patch.dict(os.environ, {"PIPES_AUTH_BACKEND": "COGNITO"})
@override_settings(
    AWS_COGNITO_USER_POOL_ID="us-east-1_TESTPOOL",
    AWS_COGNITO_APP_CLIENT_ID="test-client-id",
    AWS_COGNITO_REGION="us-east-1",
)
class CognitoRegisterConfirmViewInvitationTest(TestCase):
    def setUp(self):
        session = self.client.session
        session["_cognito_pending_registration"] = {
            "email": "invited-cognito@example.com",
            "first_name": "Alice",
            "last_name": "Smith",
            "organization": "NLR",
        }
        session.save()

    @patch("pipes.accounts.views.cognito.RegisterConfirmView.boto3.client")
    def test_valid_code_applies_pending_invitation(self, mock_boto_client):
        role = AccessRole.objects.create(name="Contributor", level=2)
        group = AccessGroup.objects.create(name="G")
        AccessInvitation.objects.create(
            email="invited-cognito@example.com",
            token="tk",
            group=group,
            role=role,
            status=InvitationStatus.SENT,
        )

        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.confirm_sign_up.return_value = {}

        self.client.post(reverse("account_register_confirm"), {"code": "123456"})

        user = User.objects.get(email="invited-cognito@example.com")
        self.assertTrue(GroupMembership.objects.filter(user=user, group=group).exists())


@override_settings(AWS_COGNITO_APP_CLIENT_ID="test-client-id", AWS_COGNITO_REGION_NAME="us-east-1", AWS_COGNITO_REGION="us-east-1")
class CognitoAuthBackendInvitationTest(TestCase):
    def setUp(self):
        self.backend = CognitoAuthBackend()
        self.request = MagicMock()
        self.request.session = {}

    @patch("pipes.accounts.auth.boto3.client")
    def test_auto_provisioned_user_applies_pending_invitation(self, mock_boto_client):
        role = AccessRole.objects.create(name="Contributor", level=2)
        group = AccessGroup.objects.create(name="G")
        AccessInvitation.objects.create(
            email="invited-autoprov@example.com",
            token="tk",
            group=group,
            role=role,
            status=InvitationStatus.SENT,
        )

        mock_cognito = MagicMock()
        mock_boto_client.return_value = mock_cognito
        mock_cognito.initiate_auth.return_value = {
            "AuthenticationResult": {"AccessToken": "test-access-token"}
        }

        result = self.backend.authenticate(
            self.request, username="invited-autoprov@example.com", password="Password1!"
        )

        self.assertIsNotNone(result)
        user = User.objects.get(email="invited-autoprov@example.com")
        self.assertTrue(GroupMembership.objects.filter(user=user, group=group).exists())
