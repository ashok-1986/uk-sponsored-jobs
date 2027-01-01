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

    def save_model(self, request, obj, form, change):
        """Every field is read-only, so a save could only write back stale values."""

    def changelist_view(self, request, extra_context=None):
        # What this person was shown, so an approval cannot cover facts a deploy changed since.
        if request.method == "GET":
            request.session["roles_seen"] = dict(LaunchRole.objects.values_list("slug", "source_hash"))
        return super().changelist_view(request, extra_context)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Mark as reviewed")
    def mark_reviewed(self, request, queryset):
        ready = queryset.exclude(source_url="").exclude(checked_on=None)
        refused = list(queryset.exclude(pk__in=ready).values_list("slug", flat=True))
        seen = request.session.get("roles_seen", {})
        count, changed = 0, []
        for role in ready:
            # The hash is in the filter too, so a load running right now cannot slip between.
            marked = seen.get(role.slug) == role.source_hash and LaunchRole.objects.filter(
                pk=role.pk, source_hash=role.source_hash
            ).update(
                review_status=LaunchRole.Review.REVIEWED, reviewed_by=request.user.email,
                reviewed_on=timezone.localdate(),
            )
            if marked:
                self.log_change(request, role, "Marked as reviewed.")
                count += 1
            else:
                changed.append(role.slug)
        if changed:
            self.message_user(
                request, f"Not marked, changed since you opened the list: {', '.join(changed)}.", level=messages.ERROR
            )
        self.message_user(request, f"Marked {count} as reviewed.")
        if refused:
            self.message_user(
                request, f"Not marked, no source or check date: {', '.join(refused)}.", level=messages.ERROR
            )
