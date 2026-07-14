from django.db import models


class PipelineRun(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("running", "Running"),
        ("completed", "Completed"),
        ("failed", "Failed"),
        ("review_required", "Review required"),
    ]

    run_id = models.UUIDField(unique=True)
    document_id = models.UUIDField()
    correlation_id = models.UUIDField()
    session_id = models.CharField(max_length=128, blank=True)
    user_external_id = models.CharField(max_length=128, blank=True)
    input_preview = models.CharField(max_length=160, blank=True)
    text_sha256 = models.CharField(max_length=64)
    mode = models.CharField(max_length=32, default="services")
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default="pending")
    error_code = models.CharField(max_length=128, blank=True)
    error_message = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.run_id} ({self.status})"


class PipelineStageExecution(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("running", "Running"),
        ("completed", "Completed"),
        ("failed", "Failed"),
        ("review_required", "Review required"),
    ]

    run = models.ForeignKey(PipelineRun, related_name="stages", on_delete=models.CASCADE)
    stage = models.CharField(max_length=96)
    service = models.CharField(max_length=96)
    endpoint = models.CharField(max_length=128)
    status = models.CharField(max_length=32, choices=STATUS_CHOICES, default="pending")
    attempts = models.PositiveIntegerField(default=0)
    input_artifacts = models.JSONField(default=list, blank=True)
    output_artifacts = models.JSONField(default=list, blank=True)
    result_status = models.CharField(max_length=64, blank=True)
    error_code = models.CharField(max_length=128, blank=True)
    error_message = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("run", "stage")]
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.stage} ({self.status})"


class ArtifactReference(models.Model):
    run = models.ForeignKey(PipelineRun, related_name="artifacts", on_delete=models.CASCADE)
    stage = models.ForeignKey(
        PipelineStageExecution,
        related_name="artifact_rows",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    schema_name = models.CharField(max_length=128)
    schema_version = models.CharField(max_length=32, default="1.0.0")
    uri = models.TextField()
    sha256 = models.CharField(max_length=64)
    document_id = models.UUIDField()
    correlation_id = models.UUIDField()
    created_at = models.DateTimeField()

    class Meta:
        unique_together = [("run", "schema_name")]
        ordering = ["schema_name"]

    def as_reference(self) -> dict:
        return {
            "run_id": str(self.run.run_id),
            "document_id": str(self.document_id),
            "correlation_id": str(self.correlation_id),
            "schema_name": self.schema_name,
            "schema_version": self.schema_version,
            "uri": self.uri,
            "sha256": self.sha256,
            "created_at": self.created_at.isoformat().replace("+00:00", "Z"),
        }
