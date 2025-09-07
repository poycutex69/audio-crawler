import json
import threading
from typing import Any, Dict, List

from django.http import HttpRequest, HttpResponse, JsonResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from app.extract import extract_songs_from_url, RecognizedTrack, seconds_to_hhmmss
from .models import Job


def _run_job(job_id: int) -> None:
	job = Job.objects.get(id=job_id)
	job.status = Job.RUNNING
	job.error = None
	job.save(update_fields=["status", "error"])
	try:
		tracks: List[RecognizedTrack] = extract_songs_from_url(job.url)
		payload: List[Dict[str, Any]] = [
			{
				"start_seconds": t.start_seconds,
				"start_hhmmss": seconds_to_hhmmss(t.start_seconds),
				"title": t.title,
				"artist": t.artist,
				"album": t.album,
				"acrid": t.acrid,
				"link": t.service_link,
			}
			for t in tracks
		]
		job.result_json = payload
		job.status = Job.DONE
		job.save(update_fields=["result_json", "status"])
	except Exception as e:
		job.status = Job.FAILED
		job.error = str(e)
		job.save(update_fields=["status", "error"])


def index(request: HttpRequest) -> HttpResponse:
	if request.method == "POST":
		url = request.POST.get("url", "").strip()
		if url:
			job = Job.objects.create(url=url)
			threading.Thread(target=_run_job, args=(job.id,), daemon=True).start()
			return HttpResponseRedirect(reverse("job_detail", args=[job.id]))
	return render(request, "index.html")


def job_detail(request: HttpRequest, job_id: int) -> HttpResponse:
	job = get_object_or_404(Job, id=job_id)
	return render(request, "job_detail.html", {"job": job})


def job_status_api(request: HttpRequest, job_id: int) -> JsonResponse:
	job = get_object_or_404(Job, id=job_id)
	return JsonResponse({
		"status": job.status,
		"error": job.error,
		"result": job.result_json,
	})
