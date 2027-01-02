"""URLs for the sponsor search, companies, role discovery and shortlist."""
from django.urls import path

from jobs import views

app_name = "jobs"
urlpatterns = [
    path("", views.job_search, name="search"),
    path("discover/", views.role_discover, name="role_discover"),
    path("discover/save-degree/", views.save_degree, name="save_degree"),
    path("check/", views.employer_check, name="employer_check"),
    path("sponsors/<int:pk>/", views.sponsor_detail, name="sponsor_detail"),
    path("part-time/", views.part_time, name="part_time"),
    path("shortlist/", views.shortlist, name="shortlist"),
    path("pay/", views.pay_check, name="pay_check"),
    path("saved/", views.save_employer, name="save_employer"),
    path("saved/prep/<int:pk>/", views.save_prep, name="save_prep"),
    path("saved/<int:pk>/", views.update_saved, name="update_saved"),
    path("cv-pack/", views.cv_pack, name="cv_pack"),
    path("companies/", views.company_index, name="company_index"),
    path("companies/<str:company_number>/", views.company_detail, name="company_detail"),
    path("vacancies/", views.vacancy_list, name="vacancy_list"),
    path("vacancy/<int:pk>/", views.vacancy_detail, name="vacancy_detail"),
]
