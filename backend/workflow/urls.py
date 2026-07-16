from __future__ import annotations

from django.urls import path

from . import views


urlpatterns = [
    path("health/", views.health, name="workflow-health"),
    path("runs/", views.runs, name="workflow-runs"),
    path("runs/<uuid:run_id>/", views.run_detail, name="workflow-run-detail"),
    path("runs/<uuid:run_id>/artifacts/<str:schema_name>/", views.artifact_detail, name="workflow-artifact-detail"),
    path("gold-set.jsonl", views.gold_set_jsonl, name="workflow-gold-set-jsonl"),
    path("stages/", views.stages, name="workflow-stages"),
]
