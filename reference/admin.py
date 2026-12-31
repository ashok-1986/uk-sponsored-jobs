"""Staff review of launch roles. The CSV file holds the facts; here a person only marks them reviewed."""
from django.contrib import admin, messages
from django.contrib.auth.models import Group
from django.utils import timezone

from reference.models import LaunchRole

admin.site.unregister(Group)  # staff accounts have no groups or per-model permissions here


@admin.register(LaunchRole)
class LaunchRoleAdmin(admin.ModelAdmin):
    list_display = ["slug", "sponsor_status", "review_status", "checked_on"]
    actions = ["mark_reviewed"]

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in LaunchRole._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Mark as reviewed")
    def mark_reviewed(self, request, queryset):
        ready = queryset.exclude(source_url="").exclude(checked_on=None)
        refused = list(queryset.exclude(pk__in=ready).values_list("slug", flat=True))
        roles = list(ready)
        for role in roles:
            self.log_change(request, role, "Marked as reviewed.")
        count = ready.update(
            review_status=LaunchRole.Review.REVIEWED, reviewed_by=request.user.email, reviewed_on=timezone.localdate()
        )
        self.message_user(request, f"Marked {count} as reviewed.")
        if refused:
            self.message_user(
                request, f"Not marked, no source or check date: {', '.join(refused)}.", level=messages.ERROR
            )
