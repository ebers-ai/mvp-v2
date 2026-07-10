import { useEffect, useState } from "react";
import { ClinicalData } from "@/types/clinical";
import PipelineView from "./PipelineView";
import TreeView from "./TreeView";
import AssertionDashboard from "./AssertionDashboard";
import { FolderTree, LayoutDashboard, Send, Workflow } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useIsMobile } from "@/hooks/use-mobile";
import {
  fetchLatestPipelineState,
  PipelineRuntimeTraceEvent,
  PipelineRuntimeStatus,
} from "@/lib/api";
import {
  getPipelineRuntimeState,
  startPipelineExecution,
  subscribePipelineRuntime,
} from "@/lib/pipelineRuntime";

type ViewMode = "pipeline" | "dashboard" | "tree";

type ClinicalAppProps = {
  initialThreadId?: string | null;
};

const formatTraceDuration = (value: number): string => {
  if (!Number.isFinite(value) || value < 1000) return `${Math.max(0, Math.round(value))}ms`;
  const seconds = value / 1000;
  if (seconds < 60) return `${seconds.toFixed(2)}s`;
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return `${minutes}m ${remainder.toFixed(1)}s`;
};

const ClinicalApp = ({ initialThreadId = null }: ClinicalAppProps) => {
  const [inputText, setInputText] = useState("");
  const [viewMode, setViewMode] = useState<ViewMode>("pipeline");
  const [data, setData] = useState<ClinicalData | null>(null);
  const [processed, setProcessed] = useState(false);
  const [submittedTexts, setSubmittedTexts] = useState<string[]>([]);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [runtime, setRuntime] = useState(getPipelineRuntimeState());
  const [pipelineStatus, setPipelineStatus] = useState<PipelineRuntimeStatus | null>(null);
  const isMobile = useIsMobile();
  const navigate = useNavigate();

  useEffect(() => {
    if (!initialThreadId) return;
    let isCancelled = false;

    const loadThread = async () => {
      try {
        const backendData = await fetchLatestPipelineState(initialThreadId);
        if (isCancelled) return;
        if (!backendData) {
          setData(null);
          setProcessed(false);
          setSubmittedTexts([]);
          setPipelineStatus(null);
          setErrorMessage("Thread não encontrada no backend.");
          return;
        }

        const fallbackInput =
          backendData.clinical_text_raw || backendData.clinical_text || "Thread recuperada do backend";

        setData(backendData);
        setProcessed(true);
        setSubmittedTexts([fallbackInput]);
        setErrorMessage(null);
        setPipelineStatus({
          session_id: initialThreadId,
          status: "completed",
          stage: "backend-fallback",
          action: "Resultado recuperado do backend",
          progress: 100,
          error: null,
          updated_at: new Date().toISOString(),
        });
      } catch (error) {
        if (isCancelled) return;
        const message = error instanceof Error ? error.message : "Erro ao recuperar thread no backend.";
        setData(null);
        setProcessed(false);
        setSubmittedTexts([]);
        setPipelineStatus(null);
        setErrorMessage(message);
      }
    };

    void loadThread();
    return () => {
      isCancelled = true;
    };
  }, [initialThreadId]);

  useEffect(() => {
    return subscribePipelineRuntime((snapshot, event) => {
      setRuntime(snapshot);

      const isCurrentThreadRuntime =
        !!snapshot.sessionId &&
        ((initialThreadId && snapshot.sessionId === initialThreadId) || !initialThreadId);

      if (isCurrentThreadRuntime) {
        setPipelineStatus(snapshot.status);
      }

      if (event?.type === "started" && isCurrentThreadRuntime && snapshot.inputPreview) {
        setSubmittedTexts((prev) => [...prev, snapshot.inputPreview as string]);
        setErrorMessage(null);
      }

      if (event?.type === "completed") {
        const isCurrent = (initialThreadId && event.sessionId === initialThreadId) || !initialThreadId;
        if (!isCurrent) return;
        void fetchLatestPipelineState(event.sessionId)
          .then((backendData) => {
            if (!backendData) return;
            const fallbackInput =
              backendData.clinical_text_raw || backendData.clinical_text || "Thread recuperada do backend";
            setData(backendData);
            setProcessed(true);
            setSubmittedTexts([fallbackInput]);
            setErrorMessage(null);
          })
          .catch(() => undefined);
      }

      if (event?.type === "error" && isCurrentThreadRuntime) {
        setErrorMessage(event.error);
      }
    });
  }, [initialThreadId]);

  const handleProcess = async () => {
    const trimmedInput = inputText.trim();
    if (!trimmedInput) return;

    try {
      startPipelineExecution({
        input: trimmedInput,
      });
      setInputText("");
      setErrorMessage(null);
      if (initialThreadId) {
        navigate("/");
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : "Erro ao iniciar pipeline.";
      setErrorMessage(message);
    }
  };

  const isLoading = runtime.isRunning;
  const showProgress = !!pipelineStatus && (isLoading || pipelineStatus.status !== "idle");
  const progressValue = Math.min(100, Math.max(0, pipelineStatus?.progress || 0));
  const traceEvents = (pipelineStatus?.trace || []) as PipelineRuntimeTraceEvent[];

  if (isMobile) {
    return (
      <div className="flex h-full flex-col overflow-hidden bg-background">
        <div className="flex-1 overflow-y-auto p-4 pb-36">
          {showProgress ? (
            <div className="mb-3 rounded-md border border-border bg-card p-3">
              <div className="mb-2 h-2 w-full overflow-hidden rounded-full bg-secondary">
                <div
                  className={`h-full transition-all duration-300 ${
                    pipelineStatus?.status === "error"
                      ? "bg-status-error"
                      : pipelineStatus?.status === "completed"
                        ? "bg-status-success"
                        : "bg-foreground animate-pulse"
                  }`}
                  style={{ width: `${progressValue}%` }}
                />
              </div>
              <div className="flex items-center justify-between text-[10px] font-mono text-muted-foreground">
                <span>{pipelineStatus?.action || "Processando..."}</span>
                <span>{progressValue}%</span>
              </div>
            </div>
          ) : null}
          {errorMessage ? (
            <div className="mb-3 rounded-md border border-status-error/40 bg-status-error/10 p-3 text-xs font-mono text-status-error">
              {errorMessage}
            </div>
          ) : null}
          {traceEvents.length > 0 ? (
            <div className="mb-3 rounded-md border border-border bg-card p-3">
              <p className="mb-2 text-[10px] font-mono uppercase tracking-wider text-muted-foreground">
                Tracing por chamada
              </p>
              <div className="max-h-40 space-y-1 overflow-y-auto pr-1">
                {traceEvents.map((event, index) => (
                  <div
                    key={`${event.stage}-${event.operation}-${event.started_at}-${index}`}
                    className="rounded border border-border/70 bg-background px-2 py-1.5"
                  >
                    <div className="flex items-center justify-between gap-2 text-[10px] font-mono">
                      <span className="text-foreground">{event.stage} / {event.operation}</span>
                      <span className={event.status === "error" ? "text-status-error" : "text-muted-foreground"}>
                        {formatTraceDuration(event.duration_ms)}
                      </span>
                    </div>
                    {event.error ? (
                      <p className="mt-1 text-[10px] font-mono text-status-error">{event.error}</p>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>
          ) : null}
          {data && processed ? (
            viewMode === "pipeline" ? (
              <PipelineView data={data} />
            ) : viewMode === "dashboard" ? (
              <AssertionDashboard data={data} />
            ) : (
              <TreeView data={data} />
            )
          ) : (
            <div className="flex h-full flex-1 items-center justify-center" />
          )}
        </div>

        <div className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-background">
          <div className="border-b border-border px-4 py-3">
            <label className="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">
              Input Clínico
            </label>
            <div className="mt-2 flex items-center gap-2">
              <textarea
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleProcess();
                  }
                }}
                placeholder="Cole o texto clínico..."
                disabled={isLoading}
                className="min-h-[72px] w-full rounded-md border border-border bg-card px-3 py-2 font-mono text-sm text-foreground placeholder:text-muted-foreground/50 focus:outline-none focus:ring-1 focus:ring-ring resize-y"
              />
              <button
                onClick={handleProcess}
                disabled={!inputText.trim() || isLoading}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-foreground text-background transition-colors hover:bg-foreground/90 disabled:cursor-not-allowed disabled:opacity-30"
                aria-label="Enviar texto clínico"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div className="flex">
            <button
              onClick={() => setViewMode("pipeline")}
              className={`flex-1 py-3 text-xs font-mono transition-colors duration-150 ${
                viewMode === "pipeline"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <Workflow className="h-3.5 w-3.5" />
                Pipeline
              </span>
            </button>
            <button
              onClick={() => setViewMode("dashboard")}
              className={`flex-1 border-l border-border py-3 text-xs font-mono transition-colors duration-150 ${
                viewMode === "dashboard"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <LayoutDashboard className="h-3.5 w-3.5" />
                Dashboard
              </span>
            </button>
            <button
              onClick={() => setViewMode("tree")}
              className={`flex-1 border-l border-border py-3 text-xs font-mono transition-colors duration-150 ${
                viewMode === "tree"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <FolderTree className="h-3.5 w-3.5" />
                Tree
              </span>
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full overflow-hidden">
      <div className="flex w-[30%] min-w-[320px] flex-col border-r border-border bg-background">
        <div className="flex flex-1 flex-col gap-4 overflow-y-auto p-5">
          {showProgress ? (
            <div className="rounded-md border border-border bg-card p-3">
              <div className="mb-2 h-2 w-full overflow-hidden rounded-full bg-secondary">
                <div
                  className={`h-full transition-all duration-300 ${
                    pipelineStatus?.status === "error"
                      ? "bg-status-error"
                      : pipelineStatus?.status === "completed"
                        ? "bg-status-success"
                        : "bg-foreground animate-pulse"
                  }`}
                  style={{ width: `${progressValue}%` }}
                />
              </div>
              <div className="flex items-center justify-between text-xs font-mono text-muted-foreground">
                <span>{pipelineStatus?.action || "Processando..."}</span>
                <span>{progressValue}%</span>
              </div>
            </div>
          ) : null}
          {errorMessage ? (
            <div className="rounded-md border border-status-error/40 bg-status-error/10 p-3 text-xs font-mono text-status-error">
              {errorMessage}
            </div>
          ) : null}
          {traceEvents.length > 0 ? (
            <div className="rounded-md border border-border bg-card p-3">
              <p className="mb-2 text-xs font-mono uppercase tracking-wider text-muted-foreground">
                Tracing por chamada
              </p>
              <div className="max-h-52 space-y-1 overflow-y-auto pr-1">
                {traceEvents.map((event, index) => (
                  <div
                    key={`${event.stage}-${event.operation}-${event.started_at}-${index}`}
                    className="rounded border border-border/70 bg-background px-2 py-1.5"
                  >
                    <div className="flex items-center justify-between gap-2 text-[11px] font-mono">
                      <span className="text-foreground">{event.stage} / {event.operation}</span>
                      <span className={event.status === "error" ? "text-status-error" : "text-muted-foreground"}>
                        {formatTraceDuration(event.duration_ms)}
                      </span>
                    </div>
                    {event.error ? (
                      <p className="mt-1 text-[10px] font-mono text-status-error">{event.error}</p>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>
          ) : null}
          <div className="flex min-h-[260px] flex-1 flex-col rounded-lg border border-border bg-card">
            <label className="text-xs font-mono uppercase tracking-wider text-muted-foreground">
              Entrada Clínica
            </label>
            <div className="mt-2 min-h-0 flex-1 overflow-y-auto rounded-md border border-border bg-background p-3">
              {submittedTexts.length > 0 ? (
                <div className="space-y-2">
                  {submittedTexts.map((message, index) => (
                    <div key={`${message}-${index}`} className="flex justify-end">
                      <div className="max-w-[92%] whitespace-pre-wrap break-words rounded-md bg-accent px-3 py-2 text-xs font-mono text-foreground">
                        {message}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs font-mono text-muted-foreground">Envie o texto clínico para processar.</p>
              )}
            </div>
            <div className="mt-2 flex items-center gap-2">
              <textarea
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleProcess();
                  }
                }}
                placeholder="Digite ou cole o texto clínico..."
                disabled={isLoading}
                className="min-h-[72px] w-full rounded-md border border-border bg-background px-3 py-2 font-mono text-sm text-foreground placeholder:text-muted-foreground/50 focus:outline-none focus:ring-1 focus:ring-ring resize-y"
              />
              <button
                onClick={handleProcess}
                disabled={!inputText.trim() || isLoading}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-foreground text-background transition-colors hover:bg-foreground/90 disabled:cursor-not-allowed disabled:opacity-30"
                aria-label="Enviar texto clínico"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div className="flex overflow-hidden rounded-lg border border-border bg-card">
            <button
              onClick={() => setViewMode("pipeline")}
              className={`flex-1 py-2 text-xs font-mono transition-colors duration-150 ${
                viewMode === "pipeline"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <Workflow className="h-3.5 w-3.5" />
                Pipeline
              </span>
            </button>
            <button
              onClick={() => setViewMode("dashboard")}
              className={`flex-1 border-l border-border py-2 text-xs font-mono transition-colors duration-150 ${
                viewMode === "dashboard"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <LayoutDashboard className="h-3.5 w-3.5" />
                Dashboard
              </span>
            </button>
            <button
              onClick={() => setViewMode("tree")}
              className={`flex-1 border-l border-border py-2 text-xs font-mono transition-colors duration-150 ${
                viewMode === "tree"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <FolderTree className="h-3.5 w-3.5" />
                Tree
              </span>
            </button>
          </div>
        </div>
      </div>

      <div className="flex flex-1 flex-col overflow-hidden bg-background">
        {data && processed ? (
          <div className="flex-1 overflow-y-auto p-5">
            {viewMode === "pipeline" ? (
              <PipelineView data={data} />
            ) : viewMode === "dashboard" ? (
              <AssertionDashboard data={data} />
            ) : (
              <TreeView data={data} />
            )}
          </div>
        ) : (
          <div className="flex flex-1 items-center justify-center">
            <div className="space-y-2 text-center">
              <img
                src="/img/icon.png"
                alt="Ícone do Ebers"
                className="mx-auto h-60 w-60 rounded-md object-cover opacity-30"
              />
              <p className="font-mono text-sm text-muted-foreground">Cole o texto clínico</p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default ClinicalApp;
