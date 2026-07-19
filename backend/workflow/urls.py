from __future__ import annotations

from django.urls import path

from . import prompt_views, views


urlpatterns = [
    path("health/", views.health, name="workflow-health"),
    path("prompts/", prompt_views.prompts, name="workflow-prompts"),
    path("prompts/preview/", prompt_views.prompt_preview, name="workflow-prompt-preview"),
    path("prompts/<path:key>/rollback/", prompt_views.prompt_rollback, name="workflow-prompt-rollback"),
    path("prompts/<path:key>/annotations/", prompt_views.prompt_annotations, name="workflow-prompt-annotations"),
    path("prompts/<path:key>/", prompt_views.prompt_detail, name="workflow-prompt-detail"),
    path("runs/", views.runs, name="workflow-runs"),
    path("runs/<uuid:run_id>/", views.run_detail, name="workflow-run-detail"),
    path("runs/<uuid:run_id>/artifacts/<str:schema_name>/", views.artifact_detail, name="workflow-artifact-detail"),
    path("gold-set.jsonl", views.gold_set_jsonl, name="workflow-gold-set-jsonl"),
    path("stages/", views.stages, name="workflow-stages"),
]
