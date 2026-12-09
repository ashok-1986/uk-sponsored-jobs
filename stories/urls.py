"""URLs for stories and notes."""
from django.urls import path

from stories import views

app_name = "stories"
urlpatterns = [
    path("", views.stories_index, name="index"),
    path("<slug:slug>/", views.story_detail, name="detail"),
]
