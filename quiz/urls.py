from django.urls import path

from quiz import views

app_name = "quiz"
urlpatterns = [
    path("", views.start, name="start"),
    path("<int:number>/", views.question, name="question"),
    path("result/", views.result, name="result"),
    path("delete/", views.delete, name="delete"),
]
