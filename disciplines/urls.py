"""URLs for discipline browse."""
from django.urls import path

from disciplines import views

app_name = "disciplines"
urlpatterns = [
    path("", views.discipline_index, name="index"),
    path("degree/<slug:slug>/", views.degree_detail, name="degree_detail"),
    path("skill/<slug:slug>/", views.skill_detail, name="skill_detail"),
    path("occupation/<str:code>/", views.occupation_detail, name="occupation_detail"),
]
