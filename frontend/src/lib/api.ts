import {
  AssertionDetectionData,
  ClinicalBlock,
  ClinicalChunk,
  ClinicalData,
  ClinicalEntity,
  ContextMetrics,
  JsonRecord,
} from "@/types/clinical";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
const CHAT_REQUEST_TIMEOUT_MS = 15_000;

export type ThreadListItem = {
  id: string;
  createdAt: string;
  firstLine: string;
  inputPreview: string;
  durationMs: number;
  fhirGenerated: boolean;
  snomedComplete: boolean;
  isFavorite: boolean;
};

type LatestPipelineResponse = {
  ok: boolean;
  state: Record<string, unknown>;
};

export type PipelineRuntimeStatus = {
  session_id: string;
  status: "idle" | "running" | "completed" | "error" | string;
  stage: string;
  action: string;
  progress: number;
  error: string | null;
  updated_at: string;
  trace?: PipelineRuntimeTraceEvent[];
};

export type PipelineRuntimeTraceEvent = {
  stage: string;
  operation: string;
  status: "completed" | "error" | string;
  started_at: string;
  ended_at: string;
  duration_ms: number;
  error: string | null;
  metadata?: Record<string, unknown>;
};

export type WorkflowArtifactReference = {
  run_id: string;
  document_id: string;
  correlation_id: string;
  schema_name: string;
  schema_version: string;
  uri: string;
  sha256: string;
  created_at: string;
};

export type WorkflowReviewReason = {
  stage: string;
  service: string;
  reasons: string[];
};

export type WorkflowStage = {
  stage: string;
  service: string;
  endpoint: string;
  status: string;
  attempts: number;
  input_artifacts: WorkflowArtifactReference[];
  output_artifacts: WorkflowArtifactReference[];
  result_status: string;
  started_at: string | null;
  finished_at: string | null;
  error_code: string | null;
  error_message: string | null;
};

export type WorkflowRun = {
  run_id: string;
  document_id: string;
  correlation_id: string;
  session_id: string;
  user_external_id: string | null;
  status: string;
  mode: string;
  input_preview: string;
  text_sha256: string;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  stages: WorkflowStage[];
  artifacts: Record<string, WorkflowArtifactReference>;
  review_reasons: WorkflowReviewReason[];
};

const toText = (value: unknown): string => {
  if (typeof value === "string") return value;
  if (value == null) return "";
  return String(value);
};

const fetchWithTimeout = async (
  url: string,
  init: RequestInit,
  timeoutMs = CHAT_REQUEST_TIMEOUT_MS,
): Promise<Response> => {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, {
      ...init,
      signal: controller.signal,
    });
  } finally {
    window.clearTimeout(timeoutId);
  }
};

const toRecord = (value: unknown): JsonRecord => {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return value as JsonRecord;
  }
  return {};
};

const toRecordArray = (value: unknown): JsonRecord[] => {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is JsonRecord => !!item && typeof item === "object" && !Array.isArray(item));
};

const toClinicalEntities = (value: unknown): ClinicalEntity[] => {
  return toRecordArray(value) as ClinicalEntity[];
};

const normalizeChunk = (chunk: Record<string, unknown>, index: number): ClinicalChunk => {
  const assertionDetection = toRecord(chunk.assertion_detection) as AssertionDetectionData;
  const clinicalEntities = toClinicalEntities(
    chunk.clinical_entities ?? assertionDetection.clinical_entities,
  );
  const contextMetrics = toRecord(
    chunk.context_metrics ?? assertionDetection.metrics,
  ) as ContextMetrics;

  return {
    id: Number(chunk.id ?? index),
    chunk_id: toText(chunk.chunk_id || chunk.id || index),
    paragrafo: toText(chunk.paragrafo),
    raw: toText(chunk.raw),
    anon: toText(chunk.anon),
    normalized: toText(chunk.normalized),
    clinical_category: toText(chunk.clinical_category),
    concepts_raw: toText(chunk.concepts_raw),
    concepts_anchored: toRecordArray(chunk.concepts_anchored),
    concepts_audit: toRecordArray(chunk.concepts_audit),
    concepts_text: toText(chunk.concepts_text),
    clinical_entities: clinicalEntities,
    context_debug: toRecord(chunk.context_debug ?? assertionDetection.debug),
    context_metrics: contextMetrics,
    assertion_detection: {
      ...assertionDetection,
      clinical_entities: clinicalEntities,
      metrics: contextMetrics,
    },
    primary_snomed: toRecord(chunk.primary_snomed),
    snomed_audit: toRecordArray(chunk.snomed_audit),
    fhir_structured: toRecord(chunk.fhir_structured),
    status: toText(chunk.status || "unknown"),
    error: chunk.error == null ? null : toText(chunk.error),
  };
};

const normalizeBlock = (bloco: unknown, index: number): ClinicalBlock => {
  if (bloco && typeof bloco === "object") {
    const obj = bloco as Record<string, unknown>;
    const rawLinhas = Array.isArray(obj.linhas) ? obj.linhas : [];
    return {
      titulo_detectado: toText(obj.titulo_detectado || `Bloco ${index + 1}`),
      linhas: rawLinhas.map((linha) => toText(linha)).filter((linha) => linha.length > 0),
    };
  }

  return {
    titulo_detectado: `Bloco ${index + 1}`,
    linhas: [toText(bloco)].filter((linha) => linha.length > 0),
  };
};

const mapPipelineStateToClinicalData = (state: Record<string, unknown>): ClinicalData => {
  const rawBlocos = Array.isArray(state.blocos) ? state.blocos : [];
  const blocos = rawBlocos.map((bloco, index) => normalizeBlock(bloco, index));

  const rawChunks = Array.isArray(state.chunks) ? state.chunks : [];
  const chunks = rawChunks.map((item, index) => normalizeChunk((item || {}) as Record<string, unknown>, index));

  return {
    clinical_text_raw: toText(state.clinical_text_raw),
    clinical_text: toText(state.clinical_text),
    phi_map: toRecord(state.phi_map),
    blocos,
    chunks,
    processing_metadata: toRecord(state.processing_metadata) as ClinicalData["processing_metadata"],
  };
};

export async function processPipelineInput(input: string, sessionId: string): Promise<void> {
  const maxAttempts = 3;

  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    const response = await fetchWithTimeout(`${API_BASE_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ input, session_id: sessionId }),
    });

    if (response.ok) return;

    const detail = await response.text();
    const retryAfterHeader = response.headers.get("Retry-After");
    const retryAfterSeconds = retryAfterHeader ? Number.parseInt(retryAfterHeader, 10) : NaN;
    const shouldRetry = response.status === 429 && attempt < maxAttempts;

    if (shouldRetry) {
      const waitMs = Number.isFinite(retryAfterSeconds)
        ? Math.max(300, retryAfterSeconds * 1000)
        : 1200 * attempt;
      await new Promise((resolve) => setTimeout(resolve, waitMs));
      continue;
    }

    throw new Error(`Falha no processamento (${response.status}): ${detail}`);
  }
}

export async function processPipelineInputWithUser(
  input: string,
  sessionId: string,
  userId: string | null,
): Promise<void> {
  const maxAttempts = 3;
  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    const response = await fetchWithTimeout(`${API_BASE_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ input, session_id: sessionId, user_id: userId || undefined }),
    });

    if (response.ok) return;

    const detail = await response.text();
    const retryAfterHeader = response.headers.get("Retry-After");
    const retryAfterSeconds = retryAfterHeader ? Number.parseInt(retryAfterHeader, 10) : NaN;
    const shouldRetry = response.status === 429 && attempt < maxAttempts;
    if (shouldRetry) {
      const waitMs = Number.isFinite(retryAfterSeconds)
        ? Math.max(300, retryAfterSeconds * 1000)
        : 1200 * attempt;
      await new Promise((resolve) => setTimeout(resolve, waitMs));
      continue;
    }
    throw new Error(`Falha no processamento (${response.status}): ${detail}`);
  }
}

export async function fetchLatestPipelineState(sessionId: string): Promise<ClinicalData | null> {
  const response = await fetch(
    `${API_BASE_URL}/pipeline/latest?session_id=${encodeURIComponent(sessionId)}`,
  );

  if (response.status === 404) {
    return null;
  }

  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`Falha ao carregar pipeline (${response.status}): ${detail}`);
  }

  const payload = (await response.json()) as LatestPipelineResponse;
  if (!payload.ok || !payload.state) return null;
  return mapPipelineStateToClinicalData(payload.state);
}

export async function waitLatestPipelineState(
  sessionId: string,
  retries = 8,
  delayMs = 400,
): Promise<ClinicalData | null> {
  for (let i = 0; i < retries; i += 1) {
    const data = await fetchLatestPipelineState(sessionId);
    if (data) return data;
    await new Promise((resolve) => setTimeout(resolve, delayMs));
  }
  return null;
}

export async function fetchPipelineStatus(sessionId: string): Promise<PipelineRuntimeStatus> {
  const response = await fetch(
    `${API_BASE_URL}/pipeline/status?session_id=${encodeURIComponent(sessionId)}`,
  );

  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`Falha ao carregar status da pipeline (${response.status}): ${detail}`);
  }

  return (await response.json()) as PipelineRuntimeStatus;
}

export async function fetchUserThreads(
  userId: string,
  limit = 30,
  offset = 0,
  favoritesOnly = false,
): Promise<{ total: number; threads: ThreadListItem[] }> {
  const params = new URLSearchParams({
    user_id: userId,
    limit: String(limit),
    offset: String(offset),
    favorites_only: favoritesOnly ? "true" : "false",
  });
  const response = await fetch(
    `${API_BASE_URL}/threads?${params.toString()}`,
  );
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`Falha ao carregar threads (${response.status}): ${detail}`);
  }
  const payload = (await response.json()) as {
    ok: boolean;
    total: number;
    threads: ThreadListItem[];
  };
  if (!payload.ok) {
    return { total: 0, threads: [] };
  }
  return { total: Number(payload.total || 0), threads: Array.isArray(payload.threads) ? payload.threads : [] };
}

export async function setThreadFavorite(
  userId: string,
  threadId: string,
  favorite: boolean,
): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/threads/${encodeURIComponent(threadId)}/favorite`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId, favorite }),
  });

  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`Falha ao atualizar favorito (${response.status}): ${detail}`);
  }
}

export async function deleteThread(userId: string, threadId: string): Promise<void> {
  const response = await fetch(
    `${API_BASE_URL}/threads/${encodeURIComponent(threadId)}?user_id=${encodeURIComponent(userId)}`,
    { method: "DELETE" },
  );

  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`Falha ao excluir thread (${response.status}): ${detail}`);
  }
}

export async function fetchWorkflowRuns(status?: string): Promise<WorkflowRun[]> {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  const response = await fetch(`${API_BASE_URL}/workflow/runs/${params.toString() ? `?${params.toString()}` : ""}`);
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`Falha ao carregar fila de revisão (${response.status}): ${detail}`);
  }
  const payload = (await response.json()) as { ok: boolean; runs?: WorkflowRun[] };
  return payload.ok && Array.isArray(payload.runs) ? payload.runs : [];
}

export async function fetchWorkflowArtifact(
  runId: string,
  schemaName: string,
): Promise<{ artifact: WorkflowArtifactReference; payload: JsonRecord }> {
  const response = await fetch(
    `${API_BASE_URL}/workflow/runs/${encodeURIComponent(runId)}/artifacts/${encodeURIComponent(schemaName)}/`,
  );
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`Falha ao carregar artefato (${response.status}): ${detail}`);
  }
  const payload = (await response.json()) as {
    ok: boolean;
    artifact: WorkflowArtifactReference;
    payload: JsonRecord;
  };
  if (!payload.ok) throw new Error("Artefato indisponível.");
  return { artifact: payload.artifact, payload: payload.payload };
}

export async function patchWorkflowArtifact(
  runId: string,
  schemaName: string,
  payload: JsonRecord,
  editedBy = "human",
): Promise<WorkflowRun> {
  const response = await fetch(
    `${API_BASE_URL}/workflow/runs/${encodeURIComponent(runId)}/artifacts/${encodeURIComponent(schemaName)}/`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ payload, edited_by: editedBy }),
    },
  );
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`Falha ao salvar correção (${response.status}): ${detail}`);
  }
  const result = (await response.json()) as { ok: boolean; run?: WorkflowRun; error?: string };
  if (!result.ok || !result.run) throw new Error(result.error || "Correção não salva.");
  return result.run;
}
