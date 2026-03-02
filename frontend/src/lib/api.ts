import { ClinicalData, ClinicalChunk } from "@/types/clinical";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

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
};

const toText = (value: unknown): string => {
  if (typeof value === "string") return value;
  if (value == null) return "";
  return String(value);
};

const normalizeChunk = (chunk: Record<string, unknown>, index: number): ClinicalChunk => {
  return {
    id: Number(chunk.id ?? index),
    raw: toText(chunk.raw),
    anon: toText(chunk.anon),
    normalized: toText(chunk.normalized),
    clinical_category: toText(chunk.clinical_category),
    concepts_text: toText(chunk.concepts_text),
    primary_snomed: (chunk.primary_snomed ?? {}) as Record<string, unknown>,
    fhir_structured: (chunk.fhir_structured ?? {}) as Record<string, unknown>,
    status: toText(chunk.status || "unknown"),
    error: chunk.error == null ? null : toText(chunk.error),
  };
};

const mapPipelineStateToClinicalData = (state: Record<string, unknown>): ClinicalData => {
  const rawBlocos = Array.isArray(state.blocos) ? state.blocos : [];
  const blocos = rawBlocos.map((bloco) => {
    if (typeof bloco === "string") return bloco;
    if (bloco && typeof bloco === "object" && "titulo_detectado" in bloco) {
      return toText((bloco as Record<string, unknown>).titulo_detectado);
    }
    return toText(bloco);
  });

  const rawChunks = Array.isArray(state.chunks) ? state.chunks : [];
  const chunks = rawChunks.map((item, index) => normalizeChunk((item || {}) as Record<string, unknown>, index));

  return {
    clinical_text_raw: toText(state.clinical_text_raw),
    clinical_text: toText(state.clinical_text),
    blocos,
    chunks,
  };
};

export async function processPipelineInput(input: string, sessionId: string): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ input, session_id: sessionId }),
  });

  if (!response.ok) {
    const detail = await response.text();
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
