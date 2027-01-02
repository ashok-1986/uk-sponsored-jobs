from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    def create_user(self, email, password=None):
        user = self.model(email=email.strip().lower())
        user.set_password(password)
        user.save(using=self._db)
        return user


class User(AbstractBaseUser):
    """Email is the login. Students give us nothing else at registration (BR-25)."""

    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=True)
    date_joined = models.DateTimeField(default=timezone.now)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    is_staff = models.BooleanField(default=False, db_default=False)  # may use /admin/ to review roles; set by hand

    objects = UserManager()
    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"

    class Meta:
        db_table = "users"

    # Django's admin asks these. Staff may do everything it offers; nobody else may do any of it.
    def has_perm(self, perm, obj=None):
        return self.is_active and self.is_staff

    def has_module_perms(self, app_label):
        return self.is_active and self.is_staff


class Profile(models.Model):
    class Mode(models.TextChoices):
        FULL_TIME = "full_time", "A full-time job that needs visa sponsorship"
        PART_TIME = "part_time", "Part-time work while studying"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    mode = models.CharField(max_length=10, choices=Mode)
    # All optional. Listed on the privacy page; CV text is never stored here.
    degree = models.CharField("degree subject", max_length=200, blank=True)
    skills = models.CharField("key skills (comma-separated)", max_length=500, blank=True)
    city = models.CharField(max_length=60, blank=True)

    class Experience(models.TextChoices):
        STUDENT = "student", "Student"
        GRADUATE = "graduate", "Recent graduate"
        EXPERIENCED = "experienced", "Experienced"

    experience = models.CharField("experience level", max_length=12, choices=Experience, blank=True, default="", db_default="")
    visa_end_date = models.DateField(null=True, blank=True)

    class CourseLevel(models.TextChoices):
        DEGREE = "degree", "Degree level or above"
        BELOW_DEGREE = "below_degree", "Below degree level"

    # Both self-entered. We do not track real hours.
    course_level = models.CharField("course level", max_length=12, choices=CourseLevel, blank=True, default="", db_default="")
    term_hours_per_week = models.PositiveSmallIntegerField("hours you work a week in term time", null=True, blank=True)
    university = models.CharField(max_length=200, blank=True, default="", db_default="")
    relocate_cities = models.CharField("cities you would move to (comma-separated)", max_length=200,
                                       blank=True, default="", db_default="")
    graduation_month = models.DateField("expected graduation month", null=True, blank=True)
    # Email alerts: opt in, off until ticked.
    alert_new_sponsors = models.BooleanField("weekly email of new licensed sponsors in my cities",
                                             default=False, db_default=False)
    alert_threshold = models.BooleanField("notes when visa salary thresholds change", default=False, db_default=False)
    alerted_ingest_id = models.PositiveIntegerField(null=True, blank=True)  # last register version covered
    role_codes = models.JSONField(default=list, blank=True)  # SOC 2020 codes the student chose
    # The work-style quiz: six scores and when it was taken. The answers themselves are never stored.
    interest_scores = models.JSONField(null=True, blank=True)
    interest_taken_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "profiles"


class Feedback(models.Model):
    """One answer per student per page. Answering again replaces it."""

    ANSWERS = {
        "shortlist": (("yes", "Yes"), ("no", "Not really")),
        "pricing": (("yes", "Yes"), ("maybe", "Maybe"), ("no", "No")),
    }

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="feedback")
    page = models.CharField(max_length=20)
    answer = models.CharField(max_length=10)
    text = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now=True)  # when the latest answer was given

    class Meta:
        db_table = "feedback"
        constraints = [models.UniqueConstraint(fields=["user", "page"], name="one_feedback_per_page")]


class AuditLog(models.Model):
    """Security events. Never store passwords, tokens or raw email addresses here."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    event = models.CharField(max_length=40)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
    ip = models.GenericIPAddressField(null=True, blank=True)
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "audit_log"


class RateLimit(models.Model):
    """Fixed-window counters, updated with an atomic upsert in accounts/security.py."""

    key = models.CharField(max_length=128)
    window_start = models.BigIntegerField()
    count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "rate_limit"
        constraints = [
            models.UniqueConstraint(fields=["key", "window_start"], name="rate_limit_key_window")
        ]
