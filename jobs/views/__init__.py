"""Views for sponsor search, company profiles, role discovery and the shortlist."""
from jobs.views.sponsors import company_detail, company_index, employer_check, job_search, sponsor_detail
from jobs.views.roles import role_discover, save_degree, shortlist
from jobs.views.part_time import part_time
from jobs.views.cv import cv_pack
from jobs.views.vacancies import vacancy_detail, vacancy_list
from jobs.views.saved import save_employer, save_prep, update_saved
from jobs.views.pay import pay_check
