from django.db import models


class Job(models.Model):
	PENDING = "pending"
	RUNNING = "running"
	DONE = "done"
	FAILED = "failed"

	STATUS_CHOICES = [
		(PENDING, "Pending"),
		(RUNNING, "Running"),
		(DONE, "Done"),
		(FAILED, "Failed"),
	]

	url = models.URLField()
	status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=PENDING)
	error = models.TextField(blank=True, null=True)
	result_json = models.JSONField(blank=True, null=True)
	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)

	def __str__(self) -> str:
		return f"Job#{self.id} {self.status}"
