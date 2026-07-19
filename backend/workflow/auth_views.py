from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from typing import Any

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods


ACCESS_TTL_SECONDS = 15 * 60
REFRESH_TTL_SECONDS = 7 * 24 * 60 * 60


def _cors(response: JsonResponse) -> JsonResponse:
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return response


def _json_body(request: HttpRequest) -> dict[str, Any]:
    if not request.body:
        return {}
    return json.loads(request.body.decode("utf-8"))


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(f"{value}{padding}".encode("ascii"))


def _jwt_secret() -> bytes:
    return str(settings.SECRET_KEY).encode("utf-8")


def _encode_jwt(payload: dict[str, Any], ttl_seconds: int, token_type: str) -> str:
    now = int(time.time())
    claims = {
        **payload,
        "iat": now,
        "exp": now + ttl_seconds,
        "type": token_type,
    }
    header = {"alg": "HS256", "typ": "JWT"}
    signing_input = ".".join(
        [
            _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8")),
            _b64url_encode(json.dumps(claims, separators=(",", ":")).encode("utf-8")),
        ]
    )
    signature = hmac.new(_jwt_secret(), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url_encode(signature)}"


def _decode_jwt(token: str, expected_type: str | None = None) -> dict[str, Any]:
    try:
        header_raw, payload_raw, signature_raw = token.split(".", 2)
    except ValueError as exc:
        raise ValueError("token inválido") from exc

    signing_input = f"{header_raw}.{payload_raw}"
    expected_signature = hmac.new(_jwt_secret(), signing_input.encode("ascii"), hashlib.sha256).digest()
    received_signature = _b64url_decode(signature_raw)
    if not hmac.compare_digest(expected_signature, received_signature):
        raise ValueError("assinatura inválida")

    header = json.loads(_b64url_decode(header_raw).decode("utf-8"))
    if header.get("alg") != "HS256":
        raise ValueError("algoritmo inválido")

    claims = json.loads(_b64url_decode(payload_raw).decode("utf-8"))
    if int(claims.get("exp") or 0) < int(time.time()):
        raise ValueError("token expirado")
    if expected_type and claims.get("type") != expected_type:
        raise ValueError("tipo de token inválido")
    return claims


def _authorization_token(request: HttpRequest) -> str:
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise ValueError("authorization bearer ausente")
    return token.strip()


def _public_user(user) -> dict[str, Any]:
    full_name = (user.get_full_name() or "").strip()
    display_name = full_name or user.get_username()
    return {
        "id": str(user.pk),
        "username": user.get_username(),
        "name": display_name,
        "email": user.email or "",
        "crm": "",
        "is_staff": bool(user.is_staff),
        "is_superuser": bool(user.is_superuser),
        "photoDataUrl": None,
    }


def _claims_for_user(user) -> dict[str, Any]:
    return {
        "sub": str(user.pk),
        "username": user.get_username(),
        "email": user.email or "",
    }


def _tokens_for_user(user) -> dict[str, Any]:
    claims = _claims_for_user(user)
    return {
        "access": _encode_jwt(claims, ACCESS_TTL_SECONDS, "access"),
        "refresh": _encode_jwt(claims, REFRESH_TTL_SECONDS, "refresh"),
        "token_type": "Bearer",
        "expires_in": ACCESS_TTL_SECONDS,
    }


def _authenticate_by_username_or_email(identifier: str, password: str):
    User = get_user_model()
    username = identifier.strip()
    user = authenticate(username=username, password=password)
    if user is not None:
        return user

    try:
        candidate = User.objects.get(email__iexact=username)
    except User.DoesNotExist:
        return None
    return authenticate(username=candidate.get_username(), password=password)


def _username_from_payload(payload: dict[str, Any]) -> str:
    username = str(payload.get("username") or "").strip()
    email = str(payload.get("email") or "").strip().lower()
    if username:
        return username
    local_part = email.partition("@")[0] if email else ""
    candidate = re.sub(r"[^a-zA-Z0-9_.-]+", ".", local_part).strip(".")
    return candidate or f"ebers-user-{int(time.time())}"


def _split_name(name: str) -> tuple[str, str]:
    parts = [part for part in name.strip().split() if part]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def register(request: HttpRequest):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    try:
        payload = _json_body(request)
        User = get_user_model()
        email = str(payload.get("email") or "").strip().lower()
        password = str(payload.get("password") or "")
        name = str(payload.get("name") or "").strip()
        username = _username_from_payload(payload)

        if not email:
            return _cors(JsonResponse({"ok": False, "error": "email_required"}, status=400))
        if not password:
            return _cors(JsonResponse({"ok": False, "error": "password_required"}, status=400))
        if User.objects.filter(email__iexact=email).exists():
            return _cors(JsonResponse({"ok": False, "error": "email_already_exists"}, status=409))
        if User.objects.filter(username__iexact=username).exists():
            return _cors(JsonResponse({"ok": False, "error": "username_already_exists"}, status=409))

        user = User(username=username, email=email)
        user.first_name, user.last_name = _split_name(name)
        try:
            validate_password(password, user=user)
        except ValidationError as exc:
            return _cors(JsonResponse({"ok": False, "error": "password_invalid", "details": exc.messages}, status=400))

        user.set_password(password)
        user.save()
        return _cors(JsonResponse({"ok": True, "user": _public_user(user), **_tokens_for_user(user)}, status=201))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=400))


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def jwt_login(request: HttpRequest):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    try:
        payload = _json_body(request)
        identifier = str(payload.get("username") or payload.get("email") or "").strip()
        password = str(payload.get("password") or "")
        user = _authenticate_by_username_or_email(identifier, password)
        if user is None or not user.is_active:
            return _cors(JsonResponse({"ok": False, "error": "invalid_credentials"}, status=401))
        return _cors(JsonResponse({"ok": True, "user": _public_user(user), **_tokens_for_user(user)}))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=400))


@csrf_exempt
@require_http_methods(["POST", "OPTIONS"])
def jwt_refresh(request: HttpRequest):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    try:
        payload = _json_body(request)
        claims = _decode_jwt(str(payload.get("refresh") or ""), expected_type="refresh")
        User = get_user_model()
        user = User.objects.get(pk=claims.get("sub"), is_active=True)
        return _cors(JsonResponse({"ok": True, "user": _public_user(user), **_tokens_for_user(user)}))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=401))


@require_http_methods(["GET", "OPTIONS"])
def me(request: HttpRequest):
    if request.method == "OPTIONS":
        return _cors(JsonResponse({"ok": True}))

    try:
        claims = _decode_jwt(_authorization_token(request), expected_type="access")
        User = get_user_model()
        user = User.objects.get(pk=claims.get("sub"), is_active=True)
        return _cors(JsonResponse({"ok": True, "user": _public_user(user)}))
    except Exception as exc:
        return _cors(JsonResponse({"ok": False, "error": str(exc)}, status=401))
