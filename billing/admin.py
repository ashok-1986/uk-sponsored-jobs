"""Staff give a beta student access by hand, for accounts made before the invite code granted it."""
from django.contrib import admin

from billing.models import Entitlement


@admin.register(Entitlement)
class EntitlementAdmin(admin.ModelAdmin):
    list_display = ["user", "tier", "source", "granted_at", "expires_at"]
    list_filter = ["source", "tier"]
    list_select_related = ["user"]
    exclude = ["order"]
