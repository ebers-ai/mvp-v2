from __future__ import annotations

import json
from string import Formatter
from typing import Any

from django.contrib.auth import get_user_model
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .auth_views import _authorization_token, _decode_jwt, _public_user
from .models import PromptAnnotation, PromptTemplate, PromptVersion
from .prompt_catalog import seed_prompt_templates
from .runner import call_service


def _cors(response: JsonResponse) -> JsonResponse:
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
    return response


def _json_body(request: HttpRequest) -> dict[str, Any]:
    if not request.body:
        return {}
    return json.loads(request.body.decode("utf-8"))


def _require_user(request: HttpRequest):
    claims = _decode_jwt(_authorization_token(request), expected_type="access")
    User = get_user_model()
    return User.objects.get(pk=claims.get("sub"), is_active=True)


def _is_prompt_editor(user) -> bool:
    return bool(getattr(user, "is_staff", False) or getattr(user, "is_superuser", False))


def _field_names(content: str) -> set[str]:
    names: set[str] = set()
    for _, field_name, _, _ in Formatter().parse(content):
        if not field_name:
            continue
        base_name = field_name.split(".", 1)[0].split("[", 1)[0]
        names.add(base_name)
    return names


def _placeholder_names(placeholders: list[Any]) -> set[str]:
    return {str(value).strip().strip("{}") for value in placeholders if str(value).strip()}


def _validate_prompt_content(template: PromptTemplate, content: str) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not content.strip():
        return False, ["prompt_empty"]

    required_names = _placeholder_names(template.required_placeholders or [])
    if not required_names:
        return True, []

    try:
        field_names = _field_names(content)
    except ValueError as exc:
        return False, [f"placeholder_parse_error:{exc}"]

    missing = sorted(required_names - field_names)
    if missing:
        errors.append(f"missing_placeholders:{','.join('{' + name + '}' for name in missing)}")

    unknown = sorted(field_names - required_names)
    if unknown:
        errors.append(f"unknown_placeholders:{','.join('{' + name + '}' for name in unknown)}")

    return not errors, errors


def _version_payload(version: PromptVersion) -> dict[str, Any]:
    return {
        "id": version.id,
        "content": version.content,
        "created_by": version.created_by,
        "created_at": version.created_at.isoformat(),
        "note": version.note,
        "is_valid": version.is_valid,
    }


def _prompt_payload(template: PromptTemplate, *, include_versions: bool = False) -> dict[str, Any]:
    active_version = template.active_version
    payload: dict[str, Any] = {
        "id": template.id,
        "key": template.key,
        "service": template.service,
        "label": template.label,
        "description": template.description,
        "required_placeholders": template.required_placeholders or [],
        "default_content": template.default_content,
        "active_content": active_version.content if active_version else template.default_content,
        "active_version_id": active_version.id if active_version else None,
        "updated_at": template.updated_at.isoformat(),
    }
    if include_versions:
        payload["versions"] = [_version_payload(version) for version in template.versions.all()[:30]]
    return payload


def _ensure_seeded() -> None:
    existing = PromptTemplate.objects.count()
    if existing < 5:
        seed_prompt_templates(created_by="api_seed")


@require_http_methods(["GET", "OPTIONS"])
def prompts(request: HttpRequest):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    try:
        user = _require_user(request)
        _ensure_seeded()
        templates = PromptTemplate.objects.select_related("active_version").all()
        return _cors(
            JsonResponse(
                {
                    "ok": True,
                    "can_edit": _is_prompt_editor(user),
                    "user": _public_user(user),
                    "prompts": [_prompt_payload(template) for template in templates],
                }
            )
        )
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=401))


@csrf_exempt
@require_http_methods(["GET", "PATCH", "DELETE", "OPTIONS"])
def prompt_detail(request: HttpRequest, key: str):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    try:
        user = _require_user(request)
        _ensure_seeded()
        template = PromptTemplate.objects.select_related("active_version").prefetch_related("versions").get(key=key)
    except PromptTemplate.DoesNotExist:
        return _cors(JsonResponse({"ok": False, "error": "prompt_not_found"}, status=404))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=401))

    if request.method == "GET":
        return _cors(
            JsonResponse(
                {
                    "ok": True,
                    "can_edit": _is_prompt_editor(user),
                    "prompt": _prompt_payload(template, include_versions=True),
                }
            )
        )

    if not _is_prompt_editor(user):
        return _cors(JsonResponse({"ok": False, "error": "staff_required"}, status=403))

    if request.method == "DELETE":
        try:
            template.versions.all().delete()
            template.active_version = None
            template.save(update_fields=["active_version", "updated_at"])
            template = PromptTemplate.objects.select_related("active_version").prefetch_related("versions").get(pk=template.pk)
            return _cors(JsonResponse({"ok": True, "prompt": _prompt_payload(template, include_versions=True)}))
        except Exception as exc:
            return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=400))

    try:
        body = _json_body(request)
        content = str(body.get("content") or "")
        valid, errors = _validate_prompt_content(template, content)
        if not valid:
            return _cors(JsonResponse({"ok": False, "error": "invalid_prompt", "details": errors}, status=400))

        version = PromptVersion.objects.create(
            prompt=template,
            content=content,
            created_by=user.get_username(),
            note=str(body.get("note") or "")[:240],
            is_valid=True,
        )
        template.active_version = version
        template.save(update_fields=["active_version", "updated_at"])
        template = PromptTemplate.objects.select_related("active_version").prefetch_related("versions").get(pk=template.pk)
        return _cors(JsonResponse({"ok": True, "prompt": _prompt_payload(template, include_versions=True)}))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=400))


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def prompt_rollback(request: HttpRequest, key: str):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    try:
        user = _require_user(request)
        if not _is_prompt_editor(user):
            return _cors(JsonResponse({"ok": False, "error": "staff_required"}, status=403))
        body = _json_body(request)
        version_id = int(body.get("version_id"))
        template = PromptTemplate.objects.prefetch_related("versions").get(key=key)
        version = template.versions.get(pk=version_id, is_valid=True)
        template.active_version = version
        template.save(update_fields=["active_version", "updated_at"])
        template = PromptTemplate.objects.select_related("active_version").prefetch_related("versions").get(pk=template.pk)
        return _cors(JsonResponse({"ok": True, "prompt": _prompt_payload(template, include_versions=True)}))
    except PromptTemplate.DoesNotExist:
        return _cors(JsonResponse({"ok": False, "error": "prompt_not_found"}, status=404))
    except PromptVersion.DoesNotExist:
        return _cors(JsonResponse({"ok": False, "error": "version_not_found"}, status=404))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=400))


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def prompt_preview(request: HttpRequest):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    try:
        _require_user(request)
        _ensure_seeded()
        body = _json_body(request)
        key = str(body.get("key") or body.get("prompt_key") or "").strip()
        template = PromptTemplate.objects.get(key=key)
        content = str(body.get("content") or "")
        valid, errors = _validate_prompt_content(template, content)
        if not valid:
            return _cors(JsonResponse({"ok": False, "error": "invalid_prompt", "details": errors}, status=400))
        response = call_service(
            template.service,
            "/prompts/preview",
            {
                "prompt_key": template.key,
                "content": content,
                "sample_input": str(body.get("sample_input") or ""),
                "max_terms": body.get("max_terms") or 8,
            },
        )
        return _cors(JsonResponse({"ok": True, "preview": response}))
    except PromptTemplate.DoesNotExist:
        return _cors(JsonResponse({"ok": False, "error": "prompt_not_found"}, status=404))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=400))


def _annotation_payload(annotation: PromptAnnotation) -> dict[str, Any]:
    return {
        "id": annotation.id,
        "body": annotation.body,
        "created_by": annotation.created_by,
        "created_at": annotation.created_at.isoformat(),
    }


@csrf_exempt
@require_http_methods(["GET", "POST", "OPTIONS"])
def prompt_annotations(request: HttpRequest, key: str):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    try:
        user = _require_user(request)
        template = PromptTemplate.objects.get(key=key)
    except PromptTemplate.DoesNotExist:
        return _cors(JsonResponse({"ok": False, "error": "prompt_not_found"}, status=404))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=401))

    if request.method == "GET":
        annotations = template.annotations.all()[:100]
        return _cors(JsonResponse({"ok": True, "annotations": [_annotation_payload(item) for item in annotations]}))

    try:
        body = _json_body(request)
        text = str(body.get("body") or "").strip()
        if not text:
            return _cors(JsonResponse({"ok": False, "error": "empty_annotation"}, status=400))
        annotation = PromptAnnotation.objects.create(prompt=template, body=text, created_by=user.get_username())
        return _cors(JsonResponse({"ok": True, "annotation": _annotation_payload(annotation)}, status=201))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=400))
