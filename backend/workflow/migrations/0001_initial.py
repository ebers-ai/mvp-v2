from __future__ import annotations

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="PipelineRun",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("run_id", models.UUIDField(unique=True)),
                ("document_id", models.UUIDField()),
                ("correlation_id", models.UUIDField()),
                ("session_id", models.CharField(blank=True, max_length=128)),
                ("user_external_id", models.CharField(blank=True, max_length=128)),
                ("input_preview", models.CharField(blank=True, max_length=160)),
                ("text_sha256", models.CharField(max_length=64)),
                ("mode", models.CharField(default="services", max_length=32)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Pending"),
                            ("running", "Running"),
                            ("completed", "Completed"),
                            ("failed", "Failed"),
                            ("review_required", "Review required"),
                        ],
                        default="pending",
                        max_length=32,
                    ),
                ),
                ("error_code", models.CharField(blank=True, max_length=128)),
                ("error_message", models.TextField(blank=True)),
                ("metadata", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="PipelineStageExecution",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("stage", models.CharField(max_length=96)),
                ("service", models.CharField(max_length=96)),
                ("endpoint", models.CharField(max_length=128)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Pending"),
                            ("running", "Running"),
                            ("completed", "Completed"),
                            ("failed", "Failed"),
                            ("review_required", "Review required"),
                        ],
                        default="pending",
                        max_length=32,
                    ),
                ),
                ("attempts", models.PositiveIntegerField(default=0)),
                ("input_artifacts", models.JSONField(blank=True, default=list)),
                ("output_artifacts", models.JSONField(blank=True, default=list)),
                ("result_status", models.CharField(blank=True, max_length=64)),
                ("error_code", models.CharField(blank=True, max_length=128)),
                ("error_message", models.TextField(blank=True)),
                ("started_at", models.DateTimeField(blank=True, null=True)),
                ("finished_at", models.DateTimeField(blank=True, null=True)),
                ("run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="stages", to="workflow.pipelinerun")),
            ],
            options={"ordering": ["id"], "unique_together": {("run", "stage")}},
        ),
        migrations.CreateModel(
            name="ArtifactReference",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("schema_name", models.CharField(max_length=128)),
                ("schema_version", models.CharField(default="1.0.0", max_length=32)),
                ("uri", models.TextField()),
                ("sha256", models.CharField(max_length=64)),
                ("document_id", models.UUIDField()),
                ("correlation_id", models.UUIDField()),
                ("created_at", models.DateTimeField()),
                ("run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="artifacts", to="workflow.pipelinerun")),
                (
                    "stage",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="artifact_rows",
                        to="workflow.pipelinestageexecution",
                    ),
                ),
            ],
            options={"ordering": ["schema_name"], "unique_together": {("run", "schema_name")}},
        ),
    ]
