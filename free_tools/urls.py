"""URLs for free tools."""
from django.contrib.auth.decorators import login_not_required
from django.urls import path
from django.views.generic import RedirectView

from free_tools import views

moved = login_not_required(RedirectView.as_view(pattern_name="free_tools:how_it_works", permanent=True))

app_name = "free_tools"
urlpatterns = [
    path("tools/visa-runway/", views.visa_runway_planner, name="visa_runway"),
    path("tools/occupations/", views.occupation_redirect, name="occupation_index"),
    path("tools/occupations/<str:soc_code>/", views.occupation_redirect, name="occupation_detail"),
    path("how-it-works/", views.how_it_works, name="how_it_works"),
    # Pages this one replaced; old links still land.
    path("tools/register/", moved, name="old_register"),
    path("stories/", moved, name="old_guides"),
    path("stories/how-the-names-were-matched/", moved, name="old_names_guide"),
]