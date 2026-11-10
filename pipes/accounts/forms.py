from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from pipes.accounts.models import Organization, UserProfile


class RegistrationForm(forms.Form):
    first_name = forms.CharField(max_length=150, label="First Name")
    last_name = forms.CharField(max_length=150, label="Last Name")
    email = forms.EmailField(max_length=150, label="Email")
    organization = forms.CharField(max_length=256, label="Organization")
    password1 = forms.CharField(widget=forms.PasswordInput, label="Password")
    password2 = forms.CharField(widget=forms.PasswordInput, label="Confirm password")
    agree_terms = forms.BooleanField(
        required=True,
        label="I agree to the Platform Terms and AI Assistant Terms",
        error_messages={"required": "You must agree to the terms before registering."},
    )

    def clean_organization(self):
        return self.cleaned_data["organization"].strip()

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def clean_password1(self):
        password = self.cleaned_data.get("password1")
        validate_password(password)
        return password

    def clean_password2(self):
        p1 = self.cleaned_data.get("password1")
        p2 = self.cleaned_data.get("password2")
        if p1 and p2 and p1 != p2:
            raise ValidationError("The two passwords do not match.")
        return p2

    @transaction.atomic
    def save(self):
        email = self.cleaned_data["email"]
        password = self.cleaned_data["password1"]
        org_name = self.cleaned_data["organization"]
        user = User.objects.create_user(
            username=email,
            email=email,
            password=password,
            first_name=self.cleaned_data["first_name"],
            last_name=self.cleaned_data["last_name"],
            is_active=False,
        )
        org, _ = Organization.objects.get_or_create(
            name__iexact=org_name,
            defaults={"name": org_name},
        )
        UserProfile.objects.create(user=user, organization=org)
        return user


class CognitoConfirmationCodeForm(forms.Form):
    code = forms.CharField(
        max_length=10,
        label="Verification Code",
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
    )


class CognitoForgotPasswordForm(forms.Form):
    email = forms.EmailField(max_length=150, label="Email")

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class CognitoResetPasswordForm(forms.Form):
    code = forms.CharField(
        max_length=10,
        label="Verification Code",
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
    )
    new_password1 = forms.CharField(
        label="New Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    new_password2 = forms.CharField(
        label="Confirm New Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean(self):
        cleaned_data = super().clean()
        p1 = cleaned_data.get("new_password1")
        p2 = cleaned_data.get("new_password2")
        if p1 and p2 and p1 != p2:
            self.add_error("new_password2", "The two password fields didn't match.")
        return cleaned_data


class CognitoPasswordChangeForm(forms.Form):
    old_password = forms.CharField(
        label="Current Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    new_password1 = forms.CharField(
        label="New Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    new_password2 = forms.CharField(
        label="Confirm New Password",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean(self):
        cleaned_data = super().clean()
        p1 = cleaned_data.get("new_password1")
        p2 = cleaned_data.get("new_password2")
        if p1 and p2 and p1 != p2:
            self.add_error("new_password2", "The two password fields didn't match.")
        return cleaned_data
