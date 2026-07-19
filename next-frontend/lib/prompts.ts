"use client";

import { authFetch } from "./auth";
import type {
  PromptAnnotation,
  PromptAnnotationCreateResponse,
  PromptAnnotationListResponse,
  PromptDetailResponse,
  PromptListResponse,
  PromptPreviewResponse,
  PromptTemplate
} from "./types";

const API_BASE = process.env.NEXT_PUBLIC_DJANGO_API_BASE || "http://127.0.0.1:8000";

export class PromptApiError extends Error {
  details?: string[];

  constructor(message: string, details?: string[]) {
    super(message);
    this.name = "PromptApiError";
    this.details = details;
  }
}

async function requestPromptPayload<T extends { ok: boolean; error?: string; details?: string[] }>(
  endpoint: string,
  init: RequestInit = {}
): Promise<T> {
  const response = await authFetch(`${API_BASE}${endpoint}`, init);
  let payload: T;
  try {
    payload = (await response.json()) as T;
  } catch {
    throw new PromptApiError("Falha ao interpretar resposta da API de prompts.");
  }
  if (!response.ok || !payload.ok) {
    throw new PromptApiError(payload.error || `Falha HTTP ${response.status}`, payload.details);
  }
  return payload;
}

export async function listPrompts(): Promise<{ prompts: PromptTemplate[]; canEdit: boolean }> {
  const payload = await requestPromptPayload<PromptListResponse>("/workflow/prompts/", { cache: "no-store" });
  return { prompts: payload.prompts || [], canEdit: Boolean(payload.can_edit) };
}

export async function fetchPrompt(key: string): Promise<{ prompt: PromptTemplate; canEdit: boolean }> {
  const payload = await requestPromptPayload<PromptDetailResponse>(`/workflow/prompts/${encodeURIComponent(key)}/`, {
    cache: "no-store"
  });
  if (!payload.prompt) throw new PromptApiError("Resposta sem prompt.");
  return { prompt: payload.prompt, canEdit: Boolean(payload.can_edit) };
}

export async function updatePrompt(key: string, content: string, note: string): Promise<PromptTemplate> {
  const payload = await requestPromptPayload<PromptDetailResponse>(`/workflow/prompts/${encodeURIComponent(key)}/`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content, note })
  });
  if (!payload.prompt) throw new PromptApiError("Resposta sem prompt.");
  return payload.prompt;
}

export async function deletePrompt(key: string): Promise<PromptTemplate> {
  const payload = await requestPromptPayload<PromptDetailResponse>(`/workflow/prompts/${encodeURIComponent(key)}/`, {
    method: "DELETE"
  });
  if (!payload.prompt) throw new PromptApiError("Resposta sem prompt.");
  return payload.prompt;
}

export async function listAnnotations(key: string): Promise<PromptAnnotation[]> {
  const payload = await requestPromptPayload<PromptAnnotationListResponse>(
    `/workflow/prompts/${encodeURIComponent(key)}/annotations/`,
    { cache: "no-store" }
  );
  return payload.annotations || [];
}

export async function addAnnotation(key: string, body: string): Promise<PromptAnnotation> {
  const payload = await requestPromptPayload<PromptAnnotationCreateResponse>(
    `/workflow/prompts/${encodeURIComponent(key)}/annotations/`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ body })
    }
  );
  if (!payload.annotation) throw new PromptApiError("Resposta sem anotação.");
  return payload.annotation;
}

export async function rollbackPrompt(key: string, versionId: number): Promise<PromptTemplate> {
  const payload = await requestPromptPayload<PromptDetailResponse>(
    `/workflow/prompts/${encodeURIComponent(key)}/rollback/`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ version_id: versionId })
    }
  );
  if (!payload.prompt) throw new PromptApiError("Resposta sem prompt.");
  return payload.prompt;
}

export async function previewPrompt({
  key,
  content,
  sampleInput,
  maxTerms = 8
}: {
  key: string;
  content: string;
  sampleInput: string;
  maxTerms?: number;
}): Promise<PromptPreviewResponse["preview"]> {
  const payload = await requestPromptPayload<PromptPreviewResponse>("/workflow/prompts/preview/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      key,
      content,
      sample_input: sampleInput,
      max_terms: maxTerms
    })
  });
  if (!payload.preview) throw new PromptApiError("Resposta sem preview.");
  return payload.preview;
}
