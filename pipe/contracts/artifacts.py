from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, unquote


SCHEMA_VERSION = "1.0.0"


class ArtifactError(RuntimeError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def artifact_root() -> Path:
    return Path(os.getenv("PIPE_ARTIFACT_ROOT", "pipe/artifacts")).resolve()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")


def artifact_path(run_id: str, service: str, filename: str) -> Path:
    safe_service = service.strip().replace("-", "_")
    path = artifact_root() / str(run_id) / safe_service / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def file_uri(path: Path) -> str:
    return path.resolve().as_uri()


def path_from_uri(uri: str) -> Path:
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        raise ArtifactError(f"Unsupported artifact URI scheme: {parsed.scheme or '<empty>'}")
    return Path(unquote(parsed.path)).resolve()


def write_artifact(
    *,
    run_id: str,
    document_id: str,
    correlation_id: str,
    service: str,
    schema_name: str,
    filename: str,
    payload: dict[str, Any],
    schema_version: str = SCHEMA_VERSION,
) -> dict[str, Any]:
    path = artifact_path(run_id, service, filename)
    data = json_bytes(payload)
    path.write_bytes(data)
    return {
        "run_id": run_id,
        "document_id": document_id,
        "correlation_id": correlation_id,
        "schema_name": schema_name,
        "schema_version": schema_version,
        "uri": file_uri(path),
        "sha256": sha256_bytes(data),
        "created_at": utc_now(),
    }


def load_artifact(ref: dict[str, Any]) -> dict[str, Any]:
    uri = str(ref.get("uri") or "")
    expected_sha = str(ref.get("sha256") or "")
    if not uri or not expected_sha:
        raise ArtifactError("ArtifactReference requires uri and sha256")

    path = path_from_uri(uri)
    if not path.exists():
        raise ArtifactError(f"Artifact does not exist: {path}")
    actual_sha = sha256_file(path)
    if actual_sha != expected_sha:
        raise ArtifactError(f"Artifact SHA-256 mismatch for {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def first_artifact(request_payload: dict[str, Any], *, schema_name: str | None = None) -> dict[str, Any]:
    artifacts = request_payload.get("input_artifacts") or []
    for ref in artifacts:
        if schema_name is None or ref.get("schema_name") == schema_name:
            return ref
    if schema_name:
        raise ArtifactError(f"Missing input artifact with schema_name={schema_name}")
    raise ArtifactError("Missing input artifact")


def artifacts_by_schema(request_payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for ref in request_payload.get("input_artifacts") or []:
        schema_name = str(ref.get("schema_name") or "")
        if schema_name:
            result[schema_name] = ref
    return result


def write_debug_snapshot(
    *,
    service: str,
    run_id: str,
    document_id: str,
    correlation_id: str,
    status: str,
    summary: dict[str, Any],
    input_artifacts: list[dict[str, Any]] | None = None,
    output_artifacts: list[dict[str, Any]] | None = None,
    errors: list[dict[str, Any]] | None = None,
) -> Path:
    debug_root = os.getenv("PIPE_DEBUG_ROOT", "").strip()
    debug_dir = Path(debug_root) / service if debug_root else Path("pipe") / service / "debug_states"
    debug_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "schemaVersion": SCHEMA_VERSION,
        "service": service,
        "run_id": run_id,
        "document_id": document_id,
        "correlation_id": correlation_id,
        "status": status,
        "input_artifacts": input_artifacts or [],
        "output_artifacts": output_artifacts or [],
        "summary": summary,
        "errors": errors or [],
        "created_at": utc_now(),
    }
    path = debug_dir / f"{run_id}.debug.v1.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return path
