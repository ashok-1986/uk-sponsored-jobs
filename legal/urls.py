"""URLs for legal pages."""
from django.urls import path

from legal import views

app_name = "legal"
urlpatterns = [
    path("privacy/", views.privacy, name="privacy"),
    path("terms/", views.terms, name="terms"),
]
