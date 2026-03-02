import { ClinicalData } from "@/types/clinical";

const THREAD_HISTORY_STORAGE_KEY = "ebers.thread.history.v1";

export type ThreadHistoryEntry = {
  id: string;
  createdAt: string;
  firstLine: string;
  inputPreview: string;
  durationMs: number;
  fhirGenerated: boolean;
  snomedComplete: boolean;
  data: ClinicalData;
};

const toFirstLine = (input: string): string => {
  const line = input
    .split("\n")
    .map((item) => item.trim())
    .find((item) => item.length > 0);

  if (!line) return "Sem conteúdo";
  return line.length > 84 ? `${line.slice(0, 84)}...` : line;
};

const hasObjectContent = (value: unknown): boolean => {
  return !!value && typeof value === "object" && Object.keys(value as Record<string, unknown>).length > 0;
};

const evaluateDataStatus = (data: ClinicalData) => {
  const chunks = data.chunks || [];
  const fhirGenerated = chunks.length > 0 && chunks.some((chunk) => hasObjectContent(chunk.fhir_structured));
  const snomedComplete =
    chunks.length > 0 &&
    chunks.every((chunk) => hasObjectContent(chunk.primary_snomed) && (!chunk.error || chunk.error.length === 0));

  return {
    fhirGenerated,
    snomedComplete,
  };
};

const sortByMostRecent = (entries: ThreadHistoryEntry[]): ThreadHistoryEntry[] => {
  return [...entries].sort(
    (a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime(),
  );
};

export const loadThreadHistory = (): ThreadHistoryEntry[] => {
  if (typeof window === "undefined") return [];

  const raw = window.localStorage.getItem(THREAD_HISTORY_STORAGE_KEY);
  if (!raw) return [];

  try {
    const parsed = JSON.parse(raw) as ThreadHistoryEntry[];
    if (!Array.isArray(parsed)) return [];
    return sortByMostRecent(parsed);
  } catch {
    return [];
  }
};

export const saveThreadHistory = (entries: ThreadHistoryEntry[]): void => {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(THREAD_HISTORY_STORAGE_KEY, JSON.stringify(sortByMostRecent(entries)));
  window.dispatchEvent(new Event("ebers-thread-history-updated"));
};

export const upsertThreadHistoryEntry = (entry: ThreadHistoryEntry): void => {
  const current = loadThreadHistory();
  const withoutCurrent = current.filter((item) => item.id !== entry.id);
  saveThreadHistory([entry, ...withoutCurrent]);
};

export const getThreadHistoryEntry = (id: string): ThreadHistoryEntry | null => {
  return loadThreadHistory().find((entry) => entry.id === id) || null;
};

export const createThreadHistoryEntry = (params: {
  id: string;
  input: string;
  durationMs: number;
  data: ClinicalData;
}): ThreadHistoryEntry => {
  const { fhirGenerated, snomedComplete } = evaluateDataStatus(params.data);

  return {
    id: params.id,
    createdAt: new Date().toISOString(),
    firstLine: toFirstLine(params.input),
    inputPreview: params.input,
    durationMs: params.durationMs,
    fhirGenerated,
    snomedComplete,
    data: params.data,
  };
};
