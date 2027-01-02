from django import forms
from django.conf import settings
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, SetPasswordForm
from django.core.exceptions import ValidationError
from django.utils.crypto import constant_time_compare

from accounts.emails import VERIFY_SESSION_KEY, send_verification
from accounts.models import Profile, User
from accounts.security import audit
from sponsors.cities import city_options


class NoColon:
    """Labels read as written, without Django's trailing colon."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)


class RegisterForm(NoColon, forms.Form):
    mode = forms.ChoiceField(
        label="What are you looking for?", choices=Profile.Mode.choices, widget=forms.RadioSelect
    )
    email = forms.EmailField(max_length=254, widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="At least 12 characters. A short phrase is easier to remember than symbols.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # shortcut: one shared code for every student; move to a table if codes must be revoked one by one.
        if settings.INVITE_CODE:
            self.fields["invite_code"] = forms.CharField(label="Invite code", max_length=64)
            self.order_fields(["invite_code"])

    def clean_invite_code(self):
        code = self.cleaned_data["invite_code"]
        if not constant_time_compare(code, settings.INVITE_CODE):
            raise ValidationError("That invite code is not right. Check the code we gave you.")
        return code

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("email") and cleaned.get("password"):
            try:
                password_validation.validate_password(cleaned["password"], User(email=cleaned["email"]))
            except ValidationError as error:
                self.add_error("password", error)
        return cleaned


class ProfileForm(NoColon, forms.ModelForm):
    city = forms.ChoiceField(required=False)

    class Meta:
        model = Profile
        fields = ["degree", "skills", "city", "experience", "visa_end_date",
                  "university", "relocate_cities", "graduation_month", "alert_new_sponsors", "alert_threshold"]
        widgets = {"visa_end_date": forms.DateInput(attrs={"type": "date", "form": "profile-form"}, format="%Y-%m-%d"),
                   "alert_new_sponsors": forms.CheckboxInput(attrs={"form": "profile-form"}),
                   "alert_threshold": forms.CheckboxInput(attrs={"form": "profile-form"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        cities = city_options()
        saved = self.instance.city
        if saved and saved not in cities:  # never drop what the student already typed
            cities = [saved, *cities]
        self.fields["experience"].choices = [("", "Not set"), *Profile.Experience.choices]
        self.fields["city"].choices = [("", "Not set"), *((city, city) for city in cities)]
        if settings.PROFILE_EXTRAS_ENABLED:
            self.fields["graduation_month"] = forms.DateField(
                required=False, label="Expected graduation month", input_formats=["%Y-%m"],
                widget=forms.DateInput(attrs={"type": "month"}, format="%Y-%m"))
        else:
            for name in ("university", "relocate_cities", "graduation_month"):
                del self.fields[name]
        if not settings.ALERTS_ENABLED:
            del self.fields["alert_new_sponsors"], self.fields["alert_threshold"]


class HoursForm(NoColon, forms.ModelForm):
    term_hours_per_week = forms.IntegerField(required=False, min_value=0, max_value=80,
                                             label="Hours you work a week in term time")

    class Meta:
        model = Profile
        fields = ["course_level", "term_hours_per_week"]


class LoginForm(NoColon, AuthenticationForm):
    # One message for an unknown email and a wrong password, so neither reveals which accounts exist.
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "That email and password do not match an account.",
    }

    def clean_username(self):
        return self.cleaned_data["username"].strip().lower()

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if user.email_verified_at is None:
            # Only reachable with the right password, so it reveals nothing to a guesser.
            sent = send_verification(self.request, user)
            if sent:  # they just typed the right password, so the new link may sign this browser in
                self.request.session[VERIFY_SESSION_KEY] = user.pk
            audit(self.request, "login_unverified", user=user)
            raise ValidationError(
                "Confirm your email address first. "
                + ("We have just sent you a new link." if sent else "We could not send a new link just now. Try again in a few minutes."),
                code="unverified",
            )


class ResetForm(NoColon, PasswordResetForm):
    pass


class NewPasswordForm(NoColon, SetPasswordForm):
    pass
