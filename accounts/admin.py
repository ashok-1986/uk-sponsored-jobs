"""Staff read feedback here. Answers are the student's words, so nothing is editable."""
from django.contrib import admin

from accounts.models import Feedback


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ["created_at", "user", "page", "answer", "text"]
    list_filter = ["page", "answer"]
    list_select_related = ["user"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
