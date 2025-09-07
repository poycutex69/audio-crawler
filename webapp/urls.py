from django.urls import path
from . import views

urlpatterns = [
	path("", views.index, name="index"),
	path("job/<int:job_id>/", views.job_detail, name="job_detail"),
	path("api/job/<int:job_id>/status/", views.job_status_api, name="job_status_api"),
]
