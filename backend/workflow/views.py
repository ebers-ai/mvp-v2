from __future__ import annotations

import json
import shutil
from typing import Any

from django.db.models import Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from pipe.contracts.artifacts import artifact_root, load_artifact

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
    response["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
    return response


def _json_body(request: HttpRequest) -> dict[str, Any]:
    if not request.body:
        return {}
    return json.loads(request.body.decode("utf-8"))


def _remove_run_artifact_dir(run: PipelineRun) -> dict[str, Any]:
    root = artifact_root()
    run_dir = (root / str(run.run_id)).resolve()
    if not run_dir.is_relative_to(root):
        raise ValueError("Diretório de artefatos fora da raiz configurada")
    if run_dir.name != str(run.run_id):
        raise ValueError("Diretório de artefatos inválido para a run")
    if not run_dir.exists():
        return {"artifact_dir": str(run_dir), "artifact_dir_removed": False}
    if not run_dir.is_dir():
        raise ValueError(f"Caminho de artefatos não é diretório: {run_dir}")
    shutil.rmtree(run_dir)
    return {"artifact_dir": str(run_dir), "artifact_dir_removed": True}


def _jsonl_response(rows: list[dict[str, Any]], filename: str) -> HttpResponse:
    body = "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows)
    if body:
        body += "\n"
    response = HttpResponse(body, content_type="application/x-ndjson; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response["Access-Control-Allow-Methods"] = "GET, OPTIONS"
    return response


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


def _reason_items_from_payload(payload: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    for collection_name in ("assertions", "terminology_mappings", "findings"):
        items = payload.get(collection_name)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            reason = str(item.get("review_reason") or item.get("reason") or "").strip()
            if reason:
                reasons.append(reason)
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    blocked_entities = metadata.get("blocked_entities") if isinstance(metadata, dict) else None
    if isinstance(blocked_entities, list):
        for item in blocked_entities:
            if isinstance(item, dict) and item.get("reason"):
                reasons.append(str(item["reason"]))
    return reasons


def _review_reasons_for_run(run: PipelineRun, artifacts: list[ArtifactReference]) -> list[dict[str, Any]]:
    reasons: list[dict[str, Any]] = []
    for stage in run.stages.all():
        if stage.status != "review_required" and stage.result_status != "review_required":
            continue
        stage_reasons: list[str] = []
        for ref in stage.output_artifacts or []:
            schema_name = str(ref.get("schema_name") or "")
            artifact_row = next((artifact for artifact in artifacts if artifact.schema_name == schema_name), None)
            if artifact_row is None:
                continue
            try:
                payload = load_artifact(artifact_row.as_reference())
            except Exception:
                continue
            if str(payload.get("status") or "") == "review_required":
                stage_reasons.extend(_reason_items_from_payload(payload))
        if not stage_reasons and stage.error_message:
            stage_reasons.append(stage.error_message)
        if not stage_reasons:
            stage_reasons.append(f"Revisão humana requerida em {stage.stage}")
        reasons.append(
            {
                "stage": stage.stage,
                "service": stage.service,
                "reasons": sorted(set(stage_reasons)),
            }
        )
    return reasons


def _run_payload(run: PipelineRun) -> dict[str, Any]:
    stages = list(run.stages.all())
    artifact_rows = list(run.artifacts.all())
    artifacts = {artifact.schema_name: artifact.as_reference() for artifact in artifact_rows}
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
        "review_reasons": _review_reasons_for_run(run, artifact_rows),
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
        status_filter = str(request.GET.get("status") or "").strip()
        queryset = PipelineRun.objects.prefetch_related("stages", "artifacts")
        if status_filter == "review_required":
            queryset = queryset.filter(
                Q(status="review_required")
                | Q(stages__status="review_required")
                | Q(stages__result_status="review_required")
            ).distinct()
        elif status_filter:
            queryset = queryset.filter(status=status_filter)
        items = [_run_payload(run) for run in queryset[:30]]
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
        artifact_cleanup = _remove_run_artifact_dir(run)
        run.delete()
        return _cors(JsonResponse({"ok": True, "deleted_run_id": deleted_run_id, **artifact_cleanup}))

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


@require_http_methods(["GET", "OPTIONS"])
def gold_set_jsonl(request: HttpRequest):
    if request.method == "OPTIONS":
        return _jsonl_response([], "human_reviews.jsonl")

    rows: list[dict[str, Any]] = []
    for run in PipelineRun.objects.all():
        metadata = run.metadata if isinstance(run.metadata, dict) else {}
        for review in metadata.get("human_reviews") or []:
            if not isinstance(review, dict):
                continue
            for diff in review.get("field_diffs") or []:
                if not isinstance(diff, dict):
                    continue
                rows.append(
                    {
                        "run_id": str(run.run_id),
                        "document_id": str(run.document_id),
                        "correlation_id": str(run.correlation_id),
                        "schema_name": review.get("schema_name"),
                        "stage": review.get("stage"),
                        "edited_by": review.get("edited_by"),
                        "review_created_at": review.get("created_at"),
                        "previous_sha256": review.get("previous_sha256"),
                        "new_sha256": review.get("new_sha256"),
                        "path": diff.get("path"),
                        "before": diff.get("before"),
                        "after": diff.get("after"),
                        "before_missing": diff.get("before_missing", False),
                        "after_missing": diff.get("after_missing", False),
                    }
                )
    return _jsonl_response(rows, "human_reviews.jsonl")
