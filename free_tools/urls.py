"""URLs for free tools."""
from django.urls import path

from free_tools import views

app_name = "free_tools"
urlpatterns = [
    path("visa-runway/", views.visa_runway_planner, name="visa_runway"),
    path("occupations/", views.occupation_redirect, name="occupation_index"),
    path("occupations/<str:soc_code>/", views.occupation_redirect, name="occupation_detail"),
    path("register/", views.sponsor_register_plain, name="register_plain"),
]