from __future__ import annotations

import json
from typing import Any

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import ArtifactReference, PipelineRun
from .runner import (
    PIPELINE_STAGES,
    load_run_artifact,
    run_pipeline,
    save_human_corrected_artifact,
    start_pipeline_background,
    text_for_resume,
)


def _cors(response: JsonResponse) -> JsonResponse:
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Headers"] = "Content-Type"
    response["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
    return response


def _json_body(request: HttpRequest) -> dict[str, Any]:
    if not request.body:
        return {}
    return json.loads(request.body.decode("utf-8"))


def _stage_payload(stage) -> dict[str, Any]:
    return {
        "stage": stage.stage,
        "service": stage.service,
        "endpoint": stage.endpoint,
        "status": stage.status,
        "attempts": stage.attempts,
        "input_artifacts": stage.input_artifacts,
        "output_artifacts": stage.output_artifacts,
        "result_status": stage.result_status,
        "started_at": stage.started_at.isoformat() if stage.started_at else None,
        "finished_at": stage.finished_at.isoformat() if stage.finished_at else None,
        "error_code": stage.error_code or None,
        "error_message": stage.error_message or None,
    }


def _run_payload(run: PipelineRun) -> dict[str, Any]:
    stages = list(run.stages.all())
    artifacts = {artifact.schema_name: artifact.as_reference() for artifact in run.artifacts.all()}
    return {
        "run_id": str(run.run_id),
        "document_id": str(run.document_id),
        "correlation_id": str(run.correlation_id),
        "session_id": run.session_id,
        "user_external_id": run.user_external_id or None,
        "status": run.status,
        "mode": run.mode,
        "input_preview": run.input_preview,
        "text_sha256": run.text_sha256,
        "error_code": run.error_code or None,
        "error_message": run.error_message or None,
        "created_at": run.created_at.isoformat(),
        "updated_at": run.updated_at.isoformat(),
        "stages": [_stage_payload(stage) for stage in stages],
        "artifacts": artifacts,
    }


@require_http_methods(["GET", "OPTIONS"])
def health(request: HttpRequest):
    return _cors(JsonResponse({"ok": True, "service": "django-workflow", "status": "ok"}))


@csrf_exempt
@require_http_methods(["GET", "POST", "OPTIONS"])
def runs(request: HttpRequest):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    if request.method == "GET":
        items = [_run_payload(run) for run in PipelineRun.objects.prefetch_related("stages", "artifacts")[:30]]
        return _cors(JsonResponse({"ok": True, "runs": items}))

    try:
        payload = _json_body(request)
        text = str(payload.get("text") or payload.get("input") or "").strip()
        session_id = str(payload.get("session_id") or "django:web").strip()
        user_id = str(payload.get("user_id") or "").strip() or None
        run_id = str(payload.get("run_id") or "").strip() or None
        if bool(payload.get("async") or payload.get("background")):
            run = start_pipeline_background(text=text, session_id=session_id, user_id=user_id, run_id=run_id)
        else:
            run = run_pipeline(text=text, session_id=session_id, user_id=user_id, run_id=run_id)
        return _cors(JsonResponse({"ok": True, "run": _run_payload(run)}, status=202))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=400))


@csrf_exempt
@require_http_methods(["GET", "POST", "DELETE", "OPTIONS"])
def run_detail(request: HttpRequest, run_id: str):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    try:
        run = PipelineRun.objects.prefetch_related("stages", "artifacts").get(run_id=run_id)
    except PipelineRun.DoesNotExist:
        return _cors(JsonResponse({"ok": False, "error": "not_found"}, status=404))

    if request.method == "DELETE":
        deleted_run_id = str(run.run_id)
        run.delete()
        return _cors(JsonResponse({"ok": True, "deleted_run_id": deleted_run_id}))

    if request.method == "POST":
        try:
            payload = _json_body(request)
            text = str(payload.get("text") or payload.get("input") or "").strip()
            session_id = str(payload.get("session_id") or run.session_id or "django:web").strip()
            user_id = str(payload.get("user_id") or run.user_external_id or "").strip() or None
            if bool(payload.get("async") or payload.get("background")):
                run = start_pipeline_background(text=text, session_id=session_id, user_id=user_id, run_id=run_id)
            else:
                run = run_pipeline(text=text, session_id=session_id, user_id=user_id, run_id=run_id)
        except Exception as exc:
            return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=400))

    return _cors(JsonResponse({"ok": True, "run": _run_payload(run)}))


@csrf_exempt
@require_http_methods(["GET", "POST", "PATCH", "OPTIONS"])
def artifact_detail(request: HttpRequest, run_id: str, schema_name: str):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    try:
        run = PipelineRun.objects.prefetch_related("stages", "artifacts").get(run_id=run_id)
    except PipelineRun.DoesNotExist:
        return _cors(JsonResponse({"ok": False, "error": "not_found"}, status=404))

    if request.method == "GET":
        try:
            artifact, payload = load_run_artifact(run, schema_name)
        except ArtifactReference.DoesNotExist:
            return _cors(JsonResponse({"ok": False, "error": "artifact_not_found"}, status=404))
        except Exception as exc:
            return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=400))
        return _cors(JsonResponse({"ok": True, "artifact": artifact.as_reference(), "payload": payload}))

    try:
        body = _json_body(request)
        corrected_payload = body.get("payload")
        if not isinstance(corrected_payload, dict):
            raise ValueError("payload deve ser um objeto JSON")
        ref = save_human_corrected_artifact(
            run=run,
            schema_name=schema_name,
            payload=corrected_payload,
            edited_by=str(body.get("edited_by") or "human"),
        )
        run = PipelineRun.objects.prefetch_related("stages", "artifacts").get(run_id=run_id)
        if bool(body.get("resume") or body.get("async") or body.get("background")):
            text = text_for_resume(run)
            run = start_pipeline_background(
                text=text,
                session_id=run.session_id or "django:web",
                user_id=run.user_external_id or None,
                run_id=str(run.run_id),
            )
        run = PipelineRun.objects.prefetch_related("stages", "artifacts").get(run_id=run_id)
        return _cors(JsonResponse({"ok": True, "artifact": ref, "run": _run_payload(run)}, status=202))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=400))


@require_http_methods(["GET", "OPTIONS"])
def stages(request: HttpRequest):
    return _cors(JsonResponse({"ok": True, "stages": PIPELINE_STAGES}))
