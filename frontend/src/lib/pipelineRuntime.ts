import {
  fetchLatestPipelineState,
  fetchPipelineStatus,
  PipelineRuntimeStatus,
  processPipelineInput,
  waitLatestPipelineState,
} from "@/lib/api";
import {
  createThreadHistoryEntry,
  getThreadHistoryEntry,
  upsertThreadHistoryEntry,
} from "@/lib/threadHistory";

const ACTIVE_RUN_STORAGE_KEY = "ebers.pipeline.active.v1";

export type PipelineRuntimeSnapshot = {
  sessionId: string | null;
  inputPreview: string | null;
  startedAt: number | null;
  isRunning: boolean;
  status: PipelineRuntimeStatus | null;
  error: string | null;
};

export type PipelineRuntimeEvent =
  | { type: "started"; sessionId: string }
  | { type: "status"; sessionId: string; status: PipelineRuntimeStatus }
  | { type: "completed"; sessionId: string }
  | { type: "error"; sessionId: string; error: string };

type Listener = (snapshot: PipelineRuntimeSnapshot, event?: PipelineRuntimeEvent) => void;

let runtimeState: PipelineRuntimeSnapshot = {
  sessionId: null,
  inputPreview: null,
  startedAt: null,
  isRunning: false,
  status: null,
  error: null,
};

const listeners = new Set<Listener>();
const monitoredSessions = new Set<string>();

const createErrorFallbackData = (inputPreview: string, errorMessage: string) => ({
  clinical_text_raw: inputPreview,
  clinical_text: inputPreview,
  blocos: [],
  chunks: [
    {
      id: 0,
      raw: inputPreview,
      anon: "",
      normalized: "",
      clinical_category: "erro",
      concepts_text: "",
      primary_snomed: {},
      fhir_structured: {},
      status: "error",
      error: errorMessage,
    },
  ],
});

const emit = (event?: PipelineRuntimeEvent) => {
  for (const listener of listeners) listener({ ...runtimeState }, event);
};

const persistActiveRun = () => {
  if (typeof window === "undefined") return;
  if (!runtimeState.isRunning || !runtimeState.sessionId) {
    window.localStorage.removeItem(ACTIVE_RUN_STORAGE_KEY);
    return;
  }
  window.localStorage.setItem(
    ACTIVE_RUN_STORAGE_KEY,
    JSON.stringify({
      sessionId: runtimeState.sessionId,
      inputPreview: runtimeState.inputPreview,
      startedAt: runtimeState.startedAt,
    }),
  );
};

const setRuntimeState = (
  next: Partial<PipelineRuntimeSnapshot>,
  event?: PipelineRuntimeEvent,
) => {
  runtimeState = { ...runtimeState, ...next };
  persistActiveRun();
  emit(event);
};

const monitorExecution = async (
  sessionId: string,
  inputPreview: string,
  startedAt: number,
  options: { resumeOnly: boolean },
) => {
  if (monitoredSessions.has(sessionId)) return;
  monitoredSessions.add(sessionId);

  let stopPolling = false;
  const statusPolling = (async () => {
    while (!stopPolling) {
      try {
        const status = await fetchPipelineStatus(sessionId);
        setRuntimeState(
          { status },
          {
            type: "status",
            sessionId,
            status,
          },
        );
        if (status.status === "completed" || status.status === "error") {
          break;
        }
      } catch {
        // Mantém polling até conclusão ou erro final da execução principal.
      }
      await new Promise((resolve) => setTimeout(resolve, 350));
    }
  })();

  try {
    if (!options.resumeOnly) {
      await processPipelineInput(inputPreview, sessionId);
    }

    let finalStatus = await fetchPipelineStatus(sessionId);
    setRuntimeState(
      { status: finalStatus },
      {
        type: "status",
        sessionId,
        status: finalStatus,
      },
    );

    while (finalStatus.status !== "completed" && finalStatus.status !== "error") {
      await new Promise((resolve) => setTimeout(resolve, 400));
      finalStatus = await fetchPipelineStatus(sessionId);
      setRuntimeState(
        { status: finalStatus },
        {
          type: "status",
          sessionId,
          status: finalStatus,
        },
      );
    }

    if (finalStatus.status !== "error") {
      let latestData = await waitLatestPipelineState(sessionId);
      if (!latestData) {
        latestData = await fetchLatestPipelineState(sessionId);
      }
      if (!latestData) {
        throw new Error("Pipeline concluída sem estado persistido para a thread.");
      }

      const durationMs = Math.max(0, Date.now() - startedAt);
      const historyEntry = createThreadHistoryEntry({
        id: sessionId,
        input: inputPreview,
        durationMs,
        data: latestData,
      });
      upsertThreadHistoryEntry(historyEntry);

      setRuntimeState(
        {
          isRunning: false,
          error: null,
          status: {
            session_id: sessionId,
            status: "completed",
            stage: finalStatus.stage || "completed",
            action: finalStatus.action || "Pipeline concluída",
            progress: 100,
            error: null,
            updated_at: new Date().toISOString(),
          },
        },
        { type: "completed", sessionId },
      );
      return;
    }

    throw new Error(finalStatus.error || "Pipeline interrompida por erro.");
  } catch (error) {
    const message =
      error instanceof Error ? error.message : "Erro desconhecido ao processar texto clínico.";
    const durationMs = Math.max(0, Date.now() - startedAt);
    const existingEntry = getThreadHistoryEntry(sessionId);
    if (!existingEntry) {
      const historyEntry = createThreadHistoryEntry({
        id: sessionId,
        input: inputPreview,
        durationMs,
        data: createErrorFallbackData(inputPreview, message),
      });
      upsertThreadHistoryEntry(historyEntry);
    }

    setRuntimeState(
      {
        isRunning: false,
        error: message,
        status: {
          session_id: sessionId,
          status: "error",
          stage: runtimeState.status?.stage || "unknown",
          action: runtimeState.status?.action || "Falha durante execução",
          progress: runtimeState.status?.progress || 0,
          error: message,
          updated_at: new Date().toISOString(),
        },
      },
      { type: "error", sessionId, error: message },
    );
  } finally {
    stopPolling = true;
    await statusPolling;
    monitoredSessions.delete(sessionId);
  }
};

export const startPipelineExecution = (params: {
  input: string;
  preferredSessionId?: string | null;
}): string => {
  const trimmedInput = params.input.trim();
  if (!trimmedInput) {
    throw new Error("Texto clínico vazio.");
  }
  if (runtimeState.isRunning) {
    throw new Error("Já existe uma pipeline em execução. Aguarde concluir ou interromper.");
  }

  const sessionId = params.preferredSessionId || `web:${crypto.randomUUID()}`;
  const startedAt = Date.now();

  setRuntimeState(
    {
      sessionId,
      inputPreview: trimmedInput,
      startedAt,
      isRunning: true,
      error: null,
      status: {
        session_id: sessionId,
        status: "running",
        stage: "preprocess",
        action: "Iniciando pipeline",
        progress: 0,
        error: null,
        updated_at: new Date().toISOString(),
      },
    },
    { type: "started", sessionId },
  );

  void monitorExecution(sessionId, trimmedInput, startedAt, { resumeOnly: false });
  return sessionId;
};

export const getPipelineRuntimeState = (): PipelineRuntimeSnapshot => ({ ...runtimeState });

export const subscribePipelineRuntime = (listener: Listener): (() => void) => {
  listeners.add(listener);
  listener({ ...runtimeState });
  return () => {
    listeners.delete(listener);
  };
};

const restoreActiveRun = () => {
  if (typeof window === "undefined") return;
  const raw = window.localStorage.getItem(ACTIVE_RUN_STORAGE_KEY);
  if (!raw) return;

  try {
    const parsed = JSON.parse(raw) as {
      sessionId?: string;
      inputPreview?: string;
      startedAt?: number;
    };
    const sessionId = parsed.sessionId || null;
    const inputPreview = parsed.inputPreview || null;
    const startedAt =
      typeof parsed.startedAt === "number" && Number.isFinite(parsed.startedAt)
        ? parsed.startedAt
        : Date.now();

    if (!sessionId || !inputPreview) {
      window.localStorage.removeItem(ACTIVE_RUN_STORAGE_KEY);
      return;
    }

    const historyEntry = getThreadHistoryEntry(sessionId);
    if (historyEntry) {
      window.localStorage.removeItem(ACTIVE_RUN_STORAGE_KEY);
      return;
    }

    setRuntimeState({
      sessionId,
      inputPreview,
      startedAt,
      isRunning: true,
      error: null,
      status: {
        session_id: sessionId,
        status: "running",
        stage: "resume",
        action: "Retomando monitoramento da pipeline",
        progress: 0,
        error: null,
        updated_at: new Date().toISOString(),
      },
    });
    void monitorExecution(sessionId, inputPreview, startedAt, { resumeOnly: true });
  } catch {
    window.localStorage.removeItem(ACTIVE_RUN_STORAGE_KEY);
  }
};

restoreActiveRun();
