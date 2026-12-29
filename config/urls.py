from django.urls import include, path

from config import views

urlpatterns = [
    path("", views.home, name="home"),
    path("api/health/", views.health, name="health"),
    path("jobs/", include("jobs.urls")),
    path("disciplines/", include("disciplines.urls")),
    path("legal/", include("legal.urls")),
    path("billing/", include("billing.urls")),
    path("", include("free_tools.urls")),
    path("", include("accounts.urls")),
]
