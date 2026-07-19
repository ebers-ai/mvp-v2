"use client";

import type { ArtifactContent, WorkflowRun, WorkflowRunResponse } from "./types";
import { authFetch, getCurrentUser } from "./auth";

const API_BASE = process.env.NEXT_PUBLIC_DJANGO_API_BASE || "http://127.0.0.1:8000";

export const API_DISPLAY_LABEL = (() => {
  try {
    const url = new URL(API_BASE);
    return `API: ${url.host}`;
  } catch {
    return "API: configurada";
  }
})();

type ApiErrorKind = "http" | "network" | "timeout" | "parse" | "application";

type ApiContext = {
  run_id?: string;
  correlation_id?: string;
};

type RequestOptions = RequestInit & {
  context?: ApiContext;
};

export class WorkflowApiError extends Error {
  kind: ApiErrorKind;
  endpoint: string;
  method: string;
  status?: number;
  duration_ms: number;
  run_id?: string;
  correlation_id?: string;

  constructor(message: string, options: {
    kind: ApiErrorKind;
    endpoint: string;
    method: string;
    duration_ms: number;
    status?: number;
    run_id?: string;
    correlation_id?: string;
  }) {
    super(message);
    this.name = "WorkflowApiError";
    this.kind = options.kind;
    this.endpoint = options.endpoint;
    this.method = options.method;
    this.status = options.status;
    this.duration_ms = options.duration_ms;
    this.run_id = options.run_id;
    this.correlation_id = options.correlation_id;
  }
}

const runIdFromEndpoint = (endpoint: string) => {
  const match = endpoint.match(/\/workflow\/runs\/([^/]+)/);
  return match?.[1];
};

const metaFromPayload = (payload: WorkflowRunResponse | undefined, context: ApiContext, endpoint: string) => ({
  run_id: context.run_id || payload?.run?.run_id || payload?.artifact?.run_id || runIdFromEndpoint(endpoint),
  correlation_id: context.correlation_id || payload?.run?.correlation_id || payload?.artifact?.correlation_id
});

const logApiIssue = (
  level: "warn" | "error",
  message: string,
  meta: {
    endpoint: string;
    method: string;
    status?: number;
    duration_ms: number;
    run_id?: string;
    correlation_id?: string;
    error?: unknown;
  }
) => {
  const error = meta.error instanceof Error ? { name: meta.error.name, message: meta.error.message } : meta.error;
  const payload = {
    severity: level,
    run_id: meta.run_id,
    endpoint: meta.endpoint,
    status: meta.status,
    duration_ms: Math.round(meta.duration_ms),
    correlation_id: meta.correlation_id,
    method: meta.method,
    error
  };
  console.warn(message, payload);
};

async function requestPayload(endpoint: string, init: RequestOptions = {}): Promise<WorkflowRunResponse> {
  const started = performance.now();
  const method = init.method || "GET";
  const context = init.context || {};
  const requestInit: RequestInit = { ...init };
  delete (requestInit as RequestOptions).context;

  try {
    const response = await authFetch(`${API_BASE}${endpoint}`, requestInit);
    const duration = performance.now() - started;
    let payload: WorkflowRunResponse;

    try {
      payload = (await response.json()) as WorkflowRunResponse;
    } catch (error) {
      const meta = metaFromPayload(undefined, context, endpoint);
      logApiIssue("error", "workflow.api.parse_error", { endpoint, method, status: response.status, duration_ms: duration, ...meta, error });
      throw new WorkflowApiError("Falha ao interpretar resposta da API", {
        kind: "parse",
        endpoint,
        method,
        status: response.status,
        duration_ms: duration,
        ...meta
      });
    }

    const meta = metaFromPayload(payload, context, endpoint);
    if (!response.ok) {
      logApiIssue("warn", "workflow.api.http_error", { endpoint, method, status: response.status, duration_ms: duration, ...meta, error: payload.error });
      throw new WorkflowApiError(payload.error || `Falha HTTP ${response.status}`, {
        kind: "http",
        endpoint,
        method,
        status: response.status,
        duration_ms: duration,
        ...meta
      });
    }

    if (!payload.ok) {
      logApiIssue("warn", "workflow.api.application_error", { endpoint, method, status: response.status, duration_ms: duration, ...meta, error: payload.error });
      throw new WorkflowApiError(payload.error || "A API recusou a operação", {
        kind: "application",
        endpoint,
        method,
        status: response.status,
        duration_ms: duration,
        ...meta
      });
    }

    return payload;
  } catch (error) {
    if (error instanceof WorkflowApiError) throw error;
    if (error instanceof DOMException && error.name === "AbortError") throw error;

    const duration = performance.now() - started;
    const kind: ApiErrorKind = error instanceof DOMException && error.name === "TimeoutError" ? "timeout" : "network";
    const meta = metaFromPayload(undefined, context, endpoint);
    logApiIssue("error", kind === "timeout" ? "workflow.api.timeout" : "workflow.api.network_error", {
      endpoint,
      method,
      duration_ms: duration,
      ...meta,
      error
    });
    throw new WorkflowApiError(`Falha ao conectar em ${API_DISPLAY_LABEL}. Verifique se o Django está acessível.`, {
      kind,
      endpoint,
      method,
      duration_ms: duration,
      ...meta
    });
  }
}

export async function startWorkflowRun(text: string, sessionId: string, options: RequestOptions = {}): Promise<WorkflowRun> {
  const user = getCurrentUser();
  const payload = await requestPayload("/workflow/runs/", {
    ...options,
    method: "POST",
    headers: { "Content-Type": "application/json", ...options.headers },
    body: JSON.stringify({ text, session_id: sessionId, user_id: user?.id, async: true })
  });
  if (!payload.run) throw new Error("Resposta sem run");
  return payload.run;
}

export async function fetchWorkflowRun(runId: string, options: RequestOptions = {}): Promise<WorkflowRun> {
  const payload = await requestPayload(`/workflow/runs/${runId}/`, {
    cache: "no-store",
    ...options,
    context: { run_id: runId, ...options.context }
  });
  if (!payload.run) throw new Error("Resposta sem run");
  return payload.run;
}

export async function deleteWorkflowRun(runId: string, options: RequestOptions = {}): Promise<void> {
  await requestPayload(`/workflow/runs/${runId}/`, {
    ...options,
    method: "DELETE",
    context: { run_id: runId, ...options.context }
  });
}

export async function listWorkflowRuns(status?: string, options: RequestOptions = {}): Promise<WorkflowRun[]> {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  const payload = await requestPayload(`/workflow/runs/${query}`, { cache: "no-store", ...options });
  return payload.runs || [];
}

export async function fetchArtifact(runId: string, schemaName: string, options: RequestOptions = {}): Promise<ArtifactContent> {
  const payload = await requestPayload(`/workflow/runs/${runId}/artifacts/${schemaName}/`, {
    cache: "no-store",
    ...options,
    context: { run_id: runId, ...options.context }
  });
  if (!payload.artifact || !payload.payload) throw new Error("Resposta sem artefato");
  return { artifact: payload.artifact, payload: payload.payload };
}

export async function saveArtifactCorrection(
  runId: string,
  schemaName: string,
  artifactPayload: Record<string, unknown>,
  resume = true,
  options: RequestOptions = {}
): Promise<WorkflowRun> {
  const payload = await requestPayload(`/workflow/runs/${runId}/artifacts/${schemaName}/`, {
    ...options,
    method: "PATCH",
    headers: { "Content-Type": "application/json", ...options.headers },
    body: JSON.stringify({ payload: artifactPayload, edited_by: "next-human-review", resume }),
    context: { run_id: runId, ...options.context }
  });
  if (!payload.run) throw new Error("Resposta sem run");
  return payload.run;
}
